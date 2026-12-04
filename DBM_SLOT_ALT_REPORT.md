# Report: why z3 fails on avl_h, and the slot-alternative DBM

Date: 2026-11-16. Machine: AMD Ryzen 5 7530U, 12 cores, 14 GB RAM. Solver: z3 5.3.3.

This report continues `DBM_ANALYSIS_REPORT.md`. That report explains the DBM analysis. This report explains:

1. why z3 runs out of memory on 4 avl_h systems (Section 2);
2. the slot-alternative variant of the DBM (`DBM_SLOT_ALT=1`) and its results (Sections 3 and 4);
3. why the variant is not sufficient, and what is necessary next (Sections 5 and 6).

All outputs in the examples are real outputs of the prototype.

## 1. Summary

- With `--split 3` (one system per root), z3 proves **67 of 71** avl_h systems sat in 156 s. Roots 30, 32, 38 and 40
  run out of memory (11 GB) after about 190 s.
- On these roots, Spacer proves the property **one height value at a time** (`hl > 1`, `hl > 2`, `hl > 3`, ...)
  and does not find the relation between the heights.
- The DBM bounds do not exclude the error at the hard nodes: they allow `post_s1_height - post_s0_height = 2`.
- `DBM_SLOT_ALT=1` keeps the child labels of a slot apart. It removes the value 2 at the root of systems 38 and 40,
  but z3 still runs out of memory on all 4 systems. The same 48 labels keep the value ±2.
- Cause: the property "a subtree grows only if its root was balanced" is a **disjunction** inside one label. A DBM
  is a conjunction of independent sets, so the join over the cases of the label loses it. The next step is a
  **disjunctive DBM**: a small set of DBMs per label (Section 6).

## 2. Why z3 fails

### 2.1 Split 3

Build: `avl_safe_insert_h.c -m 1 --pre avl_h --post avl_h --clean-clause --split 3`, with `MAX_DISJ=1 PRE_DATA=1
REL=must:c:td REL_PRUNE=1 REL_DBM=io DBM_INEQ_KW=*` (substitution on). 71 systems.

z3 options as in `DBM_ANALYSIS_REPORT.md` (`order_children=1`, 600 s, 11 GB).

| Root | Body labels | Predicates | Result |
|---|---|---|---|
| 29 / 31 | 973 | 4,746 | sat, 16.1 s / 16.7 s |
| **30 / 32** | 973 | 4,746 | **out of memory**, 192 s / 193 s |
| 33–36 | 835 | 4,056 | sat, 9–12 s |
| 37 / 39 | 1,317 | 6,466 | sat, 20.4 s / 21.1 s |
| **38 / 40** | 1,317 | 6,466 | **out of memory**, 178 s / 187 s |
| other 59 roots | – | – | sat |

Split 3 does not make the hard systems smaller: in split 1, each hard group held two roots with the same body. The
roots of each pair have the same size, but only one of them is hard. So the size is not the cause.

### 2.2 The easy root and the hard root

The query of root 29 (simplified):

```
Post973(...) ∧ key > data ∧ error = (... post_s1_height ...) ∧ post_s1_height <= 2 ∧ ...
```

The output root has only a right subtree. The DBM bounds give `post_s1_height <= 2`, so the heights are bounded by
small constants.

The query of root 30 (the DBM bounds that matter):

```
error = ... ∨ (post_s1_height - post_s0_height > 1) ∨ (post_s1_height - post_s0_height < -1) ∨ ...
post_s1_height - pre_s1_height  ∈ [0, 1]        ; the right subtree grows by 0 or 1
pre_s1_height  - post_s0_height ∈ [-1, 1]       ; balance of the input
post_s1_height - post_s0_height ∈ [-1, 2]       ; 2 is the error
```

The root has two subtrees of any height. The bounds allow the error value 2: the right subtree grows **and** it was
already the higher one. The program excludes this case (the rotation then happens at this node or below, and the
subtree does not grow), but the bounds do not show it.

### 2.3 What Spacer does

To see what Spacer learns, z3 ran with `fp.spacer.trace_file=FILE` and `fp.xform.slice=false` (so that the argument
numbers in the trace are the argument numbers of the system). The script `diag/trace_stats.py` reads the trace and
the system, and reports the lemmas by symbol name.

| | Root 29 (sat, 17 s) | Root 30 (stopped at 150 s, 7 GB) |
|---|---|---|
| Expanded proof obligations | 464 | **4,865** |
| Lemmas | 758 | 4,892 |
| Predicates with lemmas | 73 | **570** |
| Highest level | 9 | **5** |
| Most expanded predicate | `Post966_2` (54) | **`Post947_2`, the root (358)** |
| Lemmas with constant bounds only | 562 | 905 |
| Lemmas that relate two arguments | 86 | 639 |

Lemmas that Spacer learns on `Post955_1`, a child of the root of system 30 (`v3` is `hl`, `v4` is `hr`):

```
(> v3_5 1)
(> v3_5 2)
(or (> v3_5 3) (not post_s0_error))
(or (> v3_5 4) (not post_s0_error))
(or (not (= v3_5 3)) (not post_s0_error))
(or (> v4_6 2) (< v3_5 3) (not #37) (< post_s0_max f0_1))
```

Spacer proves the property for `hl = 2`, then for `hl = 3`, then for `hl = 4`. Each new height value needs new proof
obligations on hundreds of predicates, so the memory grows until it runs out. The atoms that occur most in the
lemmas are `hl` (467), `hr` (193), the `height` field `f1` (169) and `hl - hr` (122).

So z3 needs a relation between heights that holds for every height, and it does not find it. The DBM should give it
this relation.

## 3. The slot-alternative DBM (`DBM_SLOT_ALT=1`)

### 3.1 The idea

In the `io` mode, a slot of a parent can hold several child labels (alternatives). The standard analysis joins
their DBMs into one value per slot, and then solves each parent cube with the joined facts. The join forgets which
child goes with which parent cube and which sibling.

The variant keeps the alternatives apart:

1. For each slot, collect the distinct DBMs of its children (moved onto the parent nodes).
2. Make every combination of one alternative per slot.
3. For each combination and each parent cube, run `solve`.
4. Join the results only at the end, into the value of the parent.

A combination whose facts contradict the parent cube is infeasible and contributes nothing. With the join per slot,
the same facts are mixed with the facts of the other children, and the contradiction can disappear.

### 3.2 The algorithm

Bottom-up, for an edge (parent, child, slot j):

1. slot j: the DBM of this child (one alternative);
2. each other slot: the list of the distinct DBMs of its children with a value. If the list is empty, the edge has
   no value;
3. `_combos`: every combination of one alternative per slot. If there are more than `DBM_ALT_CAP` (64)
   combinations, the largest slot is joined into one alternative, and this repeats until the number is at most 64
   ("fallback join");
4. for each combination: `combine(parent, combination)` (all parent cubes, joined);
5. the value of the edge: the join over the combinations.

Top-down, for an edge (parent, child, slot j):

1. the base facts: the full value of the parent and the inside value of the child;
2. each sibling slot: the list of the distinct inside DBMs of its children (moved onto the parent nodes);
3. for each combination, each parent cube and each consistency cube: `solve`;
4. the value of the edge: the join over all of them, moved back to the child.

With `DBM_SLOT_ALT=0` (the default), `_combos` joins each slot into one alternative. This is the old behaviour.

### 3.3 Example

The parent has a left slot with two children: one that does not grow (`post_s0 - pre_s0 = 0`) and one that grows
(`post_s0 - pre_s0 = 1`). The parent cube says that the parent does not rotate and that its left side was higher.
For this cube the program allows only the child that does not grow.

| Analysis | Facts of the left slot | Result for the parent cube |
|---|---|---|
| join per slot | `post_s0 - pre_s0 ∈ {0, 1}` | `post_s0 - post_s1 ∈ {1, 2}` |
| alternatives | case 1: `{0}`; case 2: `{1}` | case 1: `{1}`; case 2: infeasible only if the parent cube contradicts it (Section 5) |

## 4. Results

### 4.1 The analysis

| | join per slot (`io_all`) | `DBM_SLOT_ALT=1` |
|---|---|---|
| Analysis time | 25 s | 60 s |
| Build time (71 files, split 3) | 9:13 | 9:23 |
| `solve` calls | 69,882 | 260,025 |
| Combinations (fallback joins) | – | 161,718 (6) |
| Labels without value | 315 | 323 |
| Widened sets | 9,044 | 4,744 |
| Bounds added | 47,548 | 47,772 |
| `post_n - pre_n` = `{0}` / `{0, 1}` | 32 / 108 | 42 / 98 |

### 4.2 The bound at the root of the hard systems

`post_s1_height - post_s0_height` in the query:

| Root | join per slot | `DBM_SLOT_ALT=1` |
|---|---|---|
| 30 | `[-1, 2]` | `[-1, 2]` |
| 32 | `[-2, 1]` | `[-2, 1]` |
| 38 | `[-1, 2]` | **`[-1, 1]`** |
| 40 | `[-2, 1]` | **`[-1, 1]`** |

### 4.3 Solving

| Root | join per slot | `DBM_SLOT_ALT=1` |
|---|---|---|
| 30 | out of memory, 192 s | out of memory, 193 s |
| 32 | out of memory, 193 s | out of memory, 189 s |
| 38 | out of memory, 178 s | out of memory, 153 s |
| 40 | out of memory, 187 s | out of memory, 172 s |

On roots 38 and 40 the bound at the root is now correct, but z3 still fails. Each node on the insertion path checks
its own balance with ψ, and its error flag goes up to the root. So z3 needs the relation at **every** node of the
path, not only at the root.

## 5. Why the variant is not sufficient

### 5.1 The wide labels

A diagnostic (`DBM_ROOT_DIAG=1`, Section 7) counts, over all 1,804 labels, the set of
`post_s1_height - post_s0_height`:

| | ok (in `[-1, 1]`) | `[-1..2]` | `[-2..1]` | label without value | unknown | not present |
|---|---|---|---|---|---|---|
| join per slot | 233 | 24 | 24 | 30 | 16 | 1,477 |
| `DBM_SLOT_ALT=1` | 233 | 24 | 24 | 34 | 12 | 1,477 |

The variant does not reduce the 48 wide labels.

### 5.2 One wide label in detail

A wide label (not a root) has `post_s1 - post_s0 ∈ [-2, 1]`, `post_s0 - pre_s0 ∈ {0, 1}` (the left subtree grows by 0
or 1) and `pre_s1 - pre_s0 ∈ [-1, 1]`. Its left slot has 26 alternatives:

- 24 have `post_n - pre_n = {0}`: they do not grow;
- 2 have `post_n - pre_n = {0, 1}`, with balance `pre_s1 - pre_s0 ∈ [0, 1]` and `[-1, 0]`.

The value -2 comes from these 2 children. Each of them has two cases:

| Case | `post_n - pre_n` (growth) | `pre_s1 - pre_s0` (balance) |
|---|---|---|
| grows | 1 | 0: an AVL subtree grows only if its root was balanced |
| does not grow | 0 | -1, 0 or 1 |

The DBM of the label is the join of the two cases. The join keeps each difference separately:

```
child, joined: {('L', 'A'): [0, 1], ('X', 'Y'): [-1, 0, 1]}
```

(`L - A` is the growth and `X - Y` is the balance, on the parent nodes.) The pair "grows by 1 **and** unbalanced" is
excluded by each case, but it is allowed by the joined DBM. The link "grows ⇒ balanced" is lost **inside the child
label**, before any slot join. So keeping the slot alternatives apart cannot recover it.

### 5.3 Example: the loss at the parent

The parent cube: the left side was higher (`pre_s0 - pre_s1 = 1`), the right side does not change
(`post_s1 = pre_s1`), and the parent knows that its left child is not balanced (`X - Y >= 1`). Script
`idl/corr_example.py`:

```
grow    -> Infeasible
stay    -> {('L', 'R'): [1]}
joined  -> {('L', 'R'): [1, 2]}
```

- per case: the case "grows" is infeasible, and the case "does not grow" gives `post_s0 - post_s1 = 1` (balanced);
- after the join: `post_s0 - post_s1 ∈ {1, 2}`, and 2 is the error.

This is the same failure as in Section 2.2, one level lower. It repeats at each node of the path.

### 5.4 Why a DBM cannot express it

A DBM is a conjunction of facts `x - y ∈ S`, one set for each pair. "grows ⇒ balanced" relates two different pairs:

```
(post_n - pre_n = 0) ∨ (post_n - pre_n = 1 ∧ pre_s1 - pre_s0 = 0)
```

This is a disjunction. No conjunction of independent sets is equal to it. Every DBM that contains both cases also
contains the excluded pair. So the problem is in the domain, not in the order of the joins.

## 6. Next step: a disjunctive DBM

Keep a **small set of DBMs** per label instead of one DBM:

1. `combine`: keep the result of each cube (and of each combination) as its own disjunct; remove the duplicates.
2. Transport, `solve` and the top-down pass work on each disjunct.
3. Join two disjuncts only when the set has more than `K` elements (for example `K = 4`). Join first the disjuncts
   that differ least.
4. The hook writes the disjunction of the bounds of the disjuncts into the system, or (simpler) the join, while the
   disjuncts are used only inside the analysis to find contradictions.

With the two cases of Section 5.2 kept apart, the parent of Section 5.3 gets `post_s0 - post_s1 = 1`, and the wide
labels can get `[-1, 1]`.

Cost: the number of combinations is the product of the numbers of disjuncts over the slots and the cubes. With
`K = 4`, three slots and four cubes, at most 256 `solve` calls per edge. `DBM_ALT_CAP` already limits this.

Alternative: split each label on the value of its growth (`post_n - pre_n`), like the `split` mode but on one pair.
The `split` mode on all pairs made too many states on avl bal (more than 200,000).

## 7. Other findings

- In the top-down pass, a child whose inside value is `None` (no feasible derivation bottom-up) still gets a full
  value, because the pass reads its inside value as `{}`. The diagnostic shows 4 such children of one wide label
  (`inside NONE, full [0]`). These children could be removed. This loses precision but is not unsound.
- The bound `-1 <= post_s1_height - post_s0_height <= 1` at the root of systems 38 and 40 is not enough for z3. A
  check of the variant must look at all the nodes of the path, not only at the root.

## 8. Files and reproduction

Prototype (session scratchpad, a reboot can delete it):
`/tmp/claude-1000/-home-nik-Desktop-thx-backup-TreehornX/9c3ba001-d4d4-4399-ab52-a6e8d6a37dac/scratchpad/`

| File | Content |
|---|---|
| `thx/src/treehornx/analysis/chc/EqProp/dbm.py` | `SLOT_ALT`, `ALT_CAP`, `_distinct`, `_combos`, the changed `DBMBottomUp.visit_up` and `DBMTopDown.visit_down` |
| `thx/src/treehornx/main.py` | the diagnostic `DBM_ROOT_DIAG=1` (with `DBM_STOP=1` the run ends after the analysis) |
| `dbm.py.bak3` | `dbm.py` before this change |
| `diag/trace_stats.py` | summary of a Spacer trace: `python3 trace_stats.py TRACE N SYSTEM.smt2 [--show PRED add-lemma\|expand-pob K]` |
| `diag/g029.trace`, `diag/g030.trace` | the traces of Section 2.3 |
| `idl/corr_example.py` | the example of Section 5.3 |
| `avlh/io_all_s3/` | split 3, join per slot (71 systems, `solve_o1.csv`) |
| `avlh/alt_s3/` | split 3, `DBM_SLOT_ALT=1` (71 systems); `avlh/alt_s3_hard/solve_o1.csv` |
| `avlh/diag_alt0/build.log`, `avlh/diag_alt1/build.log` | the diagnostic output of Section 5.1 |

Build with the variant:

```bash
cd $SP && SPLIT=3 ./build.sh alt_s3 must:c:td MAX_DISJ=1 PRE_DATA=1 REL_PRUNE=1 REL_DBM=io 'DBM_INEQ_KW=*' DBM_SLOT_ALT=1
```

Trace z3 on one system:

```bash
./z3 -T:150 fp.xform.slice=false fp.spacer.trace_file=g030.trace fp.spacer.global=true \
  fp.spacer.max_num_contexts=50 fp.spacer.native_mbp=false fp.spacer.gg.concretize=false fp.spacer.eq_prop=false \
  fp.spacer.order_children=1 avl_insert_POST_group030.smt2
python3 diag/trace_stats.py g030.trace 12 avl_insert_POST_group030.smt2
```
