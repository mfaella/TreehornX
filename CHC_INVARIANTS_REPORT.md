# How `scripts/chc_invariants.py` works

Date: 2026-11-20. Companion of `AVL_INSERT_REPORT.md`, which reports the results on AVL insertion. This report
explains the mechanism. Every example below is a real run of the script; the inputs are reproduced in full, the
outputs are copied from the runs (only the notation of the traces is cleaned up, see § 3).

## 1. What the script does, in one paragraph

The script reads a CHC system (an SMT-LIB2 `HORN` file), computes for every predicate a set of simple facts that hold
in **every** derivation of that predicate, and writes a new system that is satisfiable exactly when the input is, but
smaller: predicates that can never be derived are gone, and arguments that are always a constant, or always another
argument plus a constant, are removed. The facts are computed by abstract interpretation; the abstract transformer of
each clause is computed exactly by asking z3 for models. Nothing in the script depends on the names of predicates or
arguments: every argument of every predicate is treated in the same way.

```
IN.smt2 ──parse──► clauses ──packing──► pairs ──fixpoint (z3, parallel SCCs)──► facts per predicate
                                                                                   │
                                                OUT.reach / OUT.elim / OUT.conv / OUT.sets ◄──emit
```

## 2. Input: the clause representation (`load`)

A hand-written tokenizer (`parse_sexprs`) turns the file into nested Python lists. Then:

- `(declare-fun P (Int Bool ...) Bool)` records `P` as a predicate with its argument sorts (`True` = Bool, otherwise
  treated as Int).
- `(assert (forall (vars) (=> body head)))` becomes a `Clause` with
  - `vars`: the quantified variables and their sorts;
  - `body`: the predicate applications of the top-level conjunction of `body`, as `(name, [argument texts])`;
  - `phi`: the other conjuncts (the *constraint*);
  - `head`: `(name, [argument texts])`, or `None` for a query (`=> ... false`). A head that is neither a predicate nor
    `false` is negated and moved into `phi`.

Example (`lockstep.smt2`, used again in § 7):

```lisp
(declare-fun Q (Int Int) Bool)
(assert (forall ((x Int) (y Int)) (=> (and (= x 0) (= y 1)) (Q x y))))
(assert (forall ((x Int) (y Int) (x2 Int) (y2 Int)) (=> (and (Q x y) (= x2 (+ x 1)) (= y2 (+ y 1))) (Q x2 y2))))
(assert (forall ((x Int) (y Int)) (=> (and (Q x y) (<= y x)) false)))
```

| clause | body | phi | head |
|---|---|---|---|
| 1 | — | `(= x 0)`, `(= y 1)` | `Q(x, y)` |
| 2 | `Q(x, y)` | `(= x2 (+ x 1))`, `(= y2 (+ y 1))` | `Q(x2, y2)` |
| 3 | `Q(x, y)` | `(<= y x)` | query |

Our own parser is used instead of z3's because walking z3's Python objects took 217 s on the 40 MB `group005`; the
tokenizer takes about a second.

## 3. The abstract domain (`join_val`, `Val`)

For every predicate the script keeps a `Val`:

- `reached`: whether at least one derivation of the predicate has been found. A predicate never reached is **empty**
  (no derivation at all) — this is the bottom element ⊥.
- `unary[i]`: the possible values of argument `i`.
- `diff[(i, j)]`: the possible values of `arg_i − arg_j`, for the pairs chosen by packing (§ 4).

Each `unary`/`diff` entry climbs this chain (`join_val`):

```
⊥ (nothing seen) ─► {v1} ─► {v1, v2} ─► … up to K values ─► [lo, hi] ─► grows at most WIDEN times ─► ⊤ (no information)
```

- A **set** holds at most `K` values (`-k`, default 3). When a (K+1)-th value arrives, the set becomes its interval hull.
- An **interval** may grow at most `WIDEN = 2` times; the third growth gives ⊤. This guarantees that the fixpoint
  terminates even when a predicate has infinitely many values (e.g. a counter).
- A Bool argument is a set of at most two values; `{true, false}` carries no information.

The facts are turned back into SMT-LIB by `val_smt`: a set `{a, b}` becomes `(or (= t a) (= t b))`, a singleton `(= t a)`,
an interval `(and (<= lo t) (<= t hi))`, ⊤ nothing.

In the traces below, `{…}` is a set and `[lo, hi]` an interval.

### Example 1: a counter, and the effect of K (`counter.smt2`)

```lisp
(declare-fun P (Int) Bool)
(assert (forall ((x Int)) (=> (= x 0) (P x))))
(assert (forall ((x Int) (y Int)) (=> (and (P x) (< x 10) (= y (+ x 1))) (P y))))
(assert (forall ((x Int)) (=> (and (P x) (> x 10)) false)))
```

The least model is `P = {0, 1, …, 10}`. With the default `K = 3`, the models returned by z3 and the value of `x` after
each one are:

| model | `unary[x]` | why |
|---|---|---|
| x = 0 | {0} | first derivation (clause 1) |
| x = 1 | {0, 1} | |
| x = 2 | {0, 1, 2} | K = 3 values |
| x = 3 | [0, 3] | 4 values > K: interval hull |
| x = 4 | [0, 4] | growth 1 |
| x = 5 | [0, 5] | growth 2 |
| x = 6 | ⊤ | a third growth: widened to ⊤ |

18 z3 queries; the dump says `P:` (no fact). With `-k 12` the 11 values fit in a set: the dump says
`P: (or (= x 0) (= x 1) … (= x 10))` (33 queries). This is the trade-off of `K` and `WIDEN`: a larger `K` is more
precise and costs more models per clause.

## 4. Packing: which pairs are tracked (`make_pairs`)

Tracking `x − y` for every pair of Int arguments is quadratic (a predicate with 40 arguments has 780 pairs), and most
pairs are meaningless (a key minus a height). The script uses **packing**, the technique of the Astrée analyzer: two
argument positions of a predicate are paired only if they are linked by the arithmetic of the clauses.

A union–find is built over two kinds of nodes: argument *slots* `(predicate, position)` and clause variables
`(clause, variable)`:

1. every argument of every application (body or head) links its slot to the variables occurring in it;
2. every *atom* of the constraint links all the Int variables occurring in it. Atoms are found by `atoms_of`, which
   descends only through `and`, `or`, `not`, `=>`, `xor`; any other subterm is one atom. So `(= h (+ (ite (>= a b) a b)
   1))` is one atom linking `h`, `a`, `b`, and `(= err (or (< x y) …))` is one atom linking everything inside.

Two slots of the same predicate in the same class form a pair. Only the clause structure is used, never names.

### Example 2: packing separates unrelated arguments, and an empty predicate (`packs.smt2`)

```lisp
(declare-fun A (Int Int) Bool)
(declare-fun B (Int) Bool)
(assert (forall ((k Int) (h Int)) (=> (and (> k 0) (= h 1)) (A k h))))
(assert (forall ((k Int) (h Int) (k2 Int) (h2 Int)) (=> (and (A k h) (= k2 (+ k 5)) (= h2 h)) (A k2 h2))))
(assert (forall ((k Int) (h Int)) (=> (and (A k h) (= h 2)) (B k))))
(assert (forall ((k Int)) (=> (B k) false)))
```

No atom contains both a `k`-like and an `h`-like variable, so the script reports `packing: 0 pairs`: `k − h` is never
tracked. The fixpoint finds (trace):

| model of `A` | `unary[k]` | `unary[h]` |
|---|---|---|
| k = 1, h = 1 | {1} | {1} |
| k = 2, h = 1 | {1, 2} | {1} |
| … | … | {1} |
| k = 7, h = 1 | ⊤ | {1} |

and no model at all for `B`: the clause of `B` needs `h = 2`, but the facts of `A` say `h = 1`. Dump:

```
A: (= h 1)
B: EMPTY
```

The `elim` output (real file) drops the clauses that mention `B` (including the query) and removes `h`, which is the
constant 1:

```lisp
(declare-fun A (Int) Bool)
(assert (forall ((k Int) (h Int)) (=> (and (> k 0) (= h 1) (= h 1)) (A k))))
(assert (forall ((k Int) (h Int) (k2 Int) (h2 Int)) (=> (and (A k) (= k2 (+ k 5)) (= h2 h) (= h 1) (= h2 1)) (A k2))))
```

With no query left, the system is trivially satisfiable. This is what happens, at scale, to the 2,031 empty predicates
of `group005`.

## 5. The abstract transformer: model enumeration (`solve_scc`)

For a clause `B1(…) ∧ … ∧ Bn(…) ∧ φ → H(t1, …, tm)`, the script must compute the facts of `H` that the clause can
produce, given the current facts of `B1 … Bn`. It does it exactly (the *best transformer* of the domain) by
enumerating models:

1. Replace every body application `Bi(args)` by the facts of `Bi` on `args` (`Val.smt`). The predicates themselves are
   not given to z3: the facts are their abstraction.
2. Name the head arguments: declare `__h0 … __h(m-1)` and assert `__hk = tk`.
3. Loop:
   - push; if `H` is already reached, assert **not** (facts of `H` on `__h…`);
   - `check`: if **unsat**, the clause cannot produce anything outside the current facts: done;
   - if **sat**, read the values of `__h…` in the model (a concrete derivable tuple), join it into the facts of `H`
     (`add_point`), pop, and loop.

Each model is a real tuple derivable from tuples allowed by the body facts, and the loop stops only when no such tuple
lies outside the facts of `H`. So, given the body facts, the result is the most precise value of the domain that covers
everything the clause can derive. `ite`, `max`, disjunctions and Boolean definitions in `φ` need no special handling:
z3 deals with them.

If z3 answers `unknown` (timeout, `--timeout-ms`, default 30 s per query), the head is set to ⊤ on everything, which
is always safe.

### Example 3: the exact queries for one clause (`late.smt2`, clause of `N2`)

```lisp
(declare-fun Leaf (Int) Bool)
(declare-fun N1 (Int) Bool)
(declare-fun N2 (Int Int Int) Bool)
(assert (forall ((h Int)) (=> (or (= h 1) (= h 2)) (Leaf h))))
(assert (forall ((a Int) (c Int)) (=> (and (Leaf c) (= a c)) (N1 a))))
(assert (forall ((h Int) (a Int) (b Int) (c Int))
  (=> (and (N1 a) (Leaf c) (= b c) (= h (+ (ite (>= a b) a b) 1))) (N2 h a b))))
(assert (forall ((h Int) (a Int) (b Int)) (=> (and (N2 h a b) (> h 3)) false)))
```

(A node of height `h = max(a, b) + 1` over two subtrees of height 1 or 2; the query claims `h > 3`.) When the clause of
`N2` is processed, `Leaf` and `N1` are done: `Leaf: h ∈ {1, 2}`, `N1: a ∈ {1, 2}`. The text sent to z3 (captured from
the run) is:

```lisp
(declare-fun h () Int) (declare-fun a () Int) (declare-fun b () Int) (declare-fun c () Int)   ; clause variables
(declare-fun __h0 () Int) (declare-fun __h1 () Int) (declare-fun __h2 () Int)                 ; head arguments
(assert (= b c))                                   ; φ
(assert (= h (+ (ite (>= a b) a b) 1)))            ; φ
(assert (or (= a 1) (= a 2)))                      ; facts of N1 on its argument a   (replaces (N1 a))
(assert (or (= c 1) (= c 2)))                      ; facts of Leaf on its argument c (replaces (Leaf c))
(assert (= __h0 h)) (assert (= __h1 a)) (assert (= __h2 b))
```

and the loop runs (models as returned by z3, `h, a, b` = `__h0, __h1, __h2`):

| # | asserted in the push | z3 | new facts of `N2` |
|---|---|---|---|
| 1 | nothing (`N2` not reached yet) | sat: h=3, a=2, b=1 | h ∈ {3}, a ∈ {2}, b ∈ {1}, h−a ∈ {1}, h−b ∈ {2}, a−b ∈ {1} |
| 2 | `(not (and (= __h0 3) (= __h1 2) (= __h2 1) (= (- __h0 __h1) 1) …))` | sat: h=2, a=1, b=1 | h ∈ {2,3}, a ∈ {1,2}, b ∈ {1}, h−a ∈ {1}, h−b ∈ {1,2}, a−b ∈ {0,1} |
| 3 | not (facts after #2) | sat: h=3, a=2, b=2 | b ∈ {1,2} |
| 4 | not (facts after #3) | sat: h=3, a=1, b=2 | h−a ∈ {1,2}, a−b ∈ {−1,0,1} |
| 5 | not (facts after #4) | **unsat** | done |

Final facts (dump):

```
N2: (or (= h 2) (= h 3)) (or (= a 1) (= a 2)) (or (= b 1) (= b 2))
    (or (= (- h a) 1) (= (- h a) 2)) (or (= (- h b) 1) (= (- h b) 2)) (or (= (- a b) (- 1)) (= (- a b) 0) (= (- a b) 1))
```

`h ∈ {2, 3}` contradicts the query `h > 3`.

## 6. The fixpoint: order and parallelism (`analyze`)

- **Dependency graph.** An edge `B → H` for every clause with `B` in the body and `H` in the head. Its strongly
  connected components (SCCs, iterative Tarjan, `sccs`) are the units of work.
- **Order.** An SCC is processed only when all the SCCs it depends on are finished (Kahn's algorithm over the DAG of
  SCCs: `pending` counts the unfinished dependencies). Its inputs (`ext`) are then final, so a non-recursive SCC is
  processed in **one pass** over its clauses.
- **Recursive SCCs** (a predicate depending on itself, or a cycle) loop over their clauses until no fact changes
  (`counter.smt2`, `lockstep.smt2`). Termination: every entry can only climb the finite chain of § 3.
- **Parallelism.** Ready SCCs run in a `multiprocessing` pool (`-j`, default 24). A task is pure data (clause texts and
  `Val`s); each worker builds its own z3 solvers. The SCC structure limits the parallelism: a chain of SCCs runs in
  order.
- **Skipped clauses.** A clause with an empty body predicate is not processed: it derives nothing.

Cost: the fixpoint is almost all the run time, and it is roughly proportional to the number of models (10–30 per clause
on the TreehornX systems). Measured on `group005` (3,847 predicates, 12,587 clauses), 24 workers: current encoding
403 s and 226,000 queries; with `--late-constraints` 111 s and 108,000 queries (130 s for the whole script).

## 7. The output systems (`eliminations`, `emit`)

All the modes start by dropping every clause whose body contains an empty predicate, or whose head is an empty
predicate (then the clause cannot fire: if it could, the fixpoint would have reached its head). Empty predicates are
not declared. A clause whose head is reached through other clauses but which itself never fires is kept.

### `reach`

Only the dropping above.

### `elim` (the recommended one)

For each predicate, `eliminations` chooses the arguments to remove:

- an argument whose value set is a singleton `{c}` → `("const", c)` (Int or Bool);
- among the other arguments, the pairs whose difference set is a singleton `{c}` (`x_i − x_j = c`) are merged with a
  union–find that keeps offsets; every argument that is not the root of its class becomes `("off", root, o)`, meaning
  `x = root + o`.

Then every clause is rewritten: each application, in the body **or in the head**, keeps only the remaining arguments,
and for every removed argument the equality (`(= x c)` or `(= x (+ root o))`) is added to the clause body, written on
that application's argument terms.

#### Example 4: an offset elimination (`lockstep.smt2` from § 2)

Trace (both counters go to ⊤, their difference never changes):

| model of `Q` | `unary[x]` | `unary[y]` | `diff[x − y]` |
|---|---|---|---|
| x=0, y=1 | {0} | {1} | {−1} |
| x=1, y=2 | {0, 1} | {1, 2} | {−1} |
| … | … | … | {−1} |
| x=6, y=7 | ⊤ | ⊤ | {−1} |

Dump: `Q: (= (- x y) (- 1))`. `elim` removes `x` (`x = y − 1`) and writes (real file):

```lisp
(declare-fun Q (Int) Bool)
(assert (forall ((x Int) (y Int)) (=> (and (= x 0) (= y 1) (= x (+ y (- 1)))) (Q y))))
(assert (forall ((x Int) (y Int) (x2 Int) (y2 Int))
  (=> (and (Q y) (= x2 (+ x 1)) (= y2 (+ y 1)) (= x (+ y (- 1))) (= x2 (+ y2 (- 1)))) (Q y2))))
(assert (forall ((x Int) (y Int)) (=> (and (Q y) (<= y x) (= x (+ y (- 1)))) false)))
```

The query now contains `y <= x ∧ x = y − 1`, which is unsatisfiable by itself: the solver no longer has to discover
the relation between `x` and `y`; and `Q` has one argument instead of two.

Why moving the head equalities into the body is correct: in the least model every tuple of `Q` satisfies `x = y − 1`,
so `Q(x, y) ≡ Q'(y) ∧ x = y − 1` where `Q'` is the projection. Replacing each occurrence by the right-hand side gives
the clauses above, and the least model of the new system is exactly the projection of the old one.

### `conv` and `sets`

`elim`, plus all the remaining facts of each body predicate conjoined to its occurrences — as intervals (`conv`) or as
value sets (`sets`). Example (`late.smt2`, `conv`, real file): the query becomes

```lisp
(=> (and (N2 h a b) (> h 3) (and (<= 2 h) (<= h 3)) (and (<= 1 a) (<= a 2)) … ) false)
```

whose body is unsatisfiable on its own. On the TreehornX systems these modes made Spacer **slower** (`group040`:
32 s → 48–150 s): every clause grows and, with `sets`, becomes disjunctive. They are kept for experiments only.

### `--dump FILE`

Writes the facts of every predicate as SMT-LIB text, or `EMPTY`. The names used are those of the first head
occurrence of the predicate in the input: they are for reading only, the analysis never uses them.

## 8. Why the output is equisatisfiable with the input

1. **The facts over-approximate the least model.** By induction on derivations: a tuple derived by a clause comes from
   body tuples that satisfy the body facts (induction hypothesis), so it is a model of the query of § 5 unless it
   already satisfies the facts of the head; the loop stops only on unsat, so at the end it does. `unknown` gives ⊤.
   Widening only enlarges values.
2. **Dropping** a clause with an empty body predicate removes nothing from the least model; a predicate that is empty
   has no tuple, so a clause with an empty head never fires.
3. **Eliminating** an argument that satisfies `x = c` or `x = root + o` in every tuple is the projection of § 7.
4. **Adding facts** (`conv`/`sets`) conjoins to each body occurrence a formula that every tuple of the least model
   satisfies, so no derivation is lost.

Hence a query is derivable in the output iff it is derivable in the input: sat/unsat is preserved. Checked on the six
unsafe postcondition benchmarks (sll/bst, unsat): they stay unsat after `elim`; on the 42 AVL systems (sat): they stay
sat.

## 9. Why the encoding matters: the same tree, two chains (`early.smt2` vs `late.smt2`)

TreehornX collects the children of a node one at a time (`THX<L>_0 → _1 → _2`). Without `--late-constraints`, the
constraints of the node, including `h = max(a, b) + 1`, are in the first clause, before the children are known:

```lisp
(declare-fun Leaf (Int) Bool)
(declare-fun N0 (Int Int Int) Bool)
(declare-fun N1 (Int Int Int) Bool)
(declare-fun N2 (Int Int Int) Bool)
(assert (forall ((h Int)) (=> (or (= h 1) (= h 2)) (Leaf h))))
(assert (forall ((h Int) (a Int) (b Int)) (=> (= h (+ (ite (>= a b) a b) 1)) (N0 h a b))))   ; a, b still free
(assert (forall ((h Int) (a Int) (b Int) (c Int)) (=> (and (N0 h a b) (Leaf c) (= a c)) (N1 h a b))))
(assert (forall ((h Int) (a Int) (b Int) (c Int)) (=> (and (N1 h a b) (Leaf c) (= b c)) (N2 h a b))))
(assert (forall ((h Int) (a Int) (b Int)) (=> (and (N2 h a b) (> h 3)) false)))
```

`N0` relates `h` to two **free** values. `h − a` is 1 when `a ≥ b` but `b − a + 1`, unbounded, when `b > a`: the trace
of `N0` shows `diff[h − a]` going {1} → {1, 2} → {1, 2, 3} → [1, 4] → [1, 5] → [1, 6] → ⊤, and the same for every other
entry. The relation `h = max(a, b) + 1` is a disjunction; the pairwise domain cannot hold it, so the facts of `N0` are
empty, and `N1`/`N2` inherit nothing about `h`:

```
N0:
N1: (or (= a 1) (= a 2))
N2: (or (= a 1) (= a 2)) (or (= b 1) (= b 2)) (or (= (- a b) (- 1)) (= (- a b) 0) (= (- a b) 1))      ; nothing on h
```

`late.smt2` (§ 5) is the same tree encoded the way `--late-constraints` does it: the `max` sits in the clause that has
both children, and `N0`, with nothing known yet, disappears. There `h` is computed from known values, and the facts give
`h ∈ {2, 3}` (§ 5). The early system needs 43 queries and finds nothing about `h`; the late one needs 11 and finds it.

The same thing happens in `group005`: with the current encoding no predicate of the analyzed roots gets a fact relating
a `pre_*` height and a `post_*` height; with `--late-constraints` 8 of the 16 roots do, the analysis is 3× faster and
eliminates 65 % more arguments (6,382 against 3,869). Spacer suffers from the same disjunction: its lemmas on the
current encoding are bounds like `(or (> a 3) (< b 3))`, learned value by value.

## 10. Command line

```
python scripts/chc_invariants.py IN.smt2 OUT.smt2 [options]      # writes OUT.<mode>.smt2 for each mode
```

| option | default | meaning |
|---|---|---|
| `--emit` | `reach,elim` | comma-separated output modes (§ 7) |
| `-k` | 3 | maximum size of a value set before it becomes an interval |
| `-j` | 24 | worker processes |
| `--no-pairs` | off | track only single arguments (no differences): faster, no offset elimination |
| `--timeout-ms` | 30000 | z3 timeout per query; `unknown` gives ⊤ |
| `--dump FILE` | — | write the facts of every predicate |

`WIDEN = 2` is a constant of the script. Requirements: Python ≥ 3.11 with the `z3-solver` package (not a TreehornX
dependency; TreehornX itself runs on PyPy and has no SMT binding):

```bash
uv venv -p 3.12 /tmp/chcenv && uv pip install -p /tmp/chcenv/bin/python z3-solver
/tmp/chcenv/bin/python scripts/chc_invariants.py IN.smt2 OUT.smt2 --emit elim -j 8
```

## 11. Limits

- **Only pairs.** The domain relates at most two arguments, through their difference. It cannot express a correlation
  such as "the subtree grew by 1 only if it was balanced" (`(post − pre = 0) ∨ (post − pre = 1 ∧ left = right)`). This
  is why, on AVL insertion, no root's error flag becomes the constant `false` and Spacer still has to finish the proof.
- **Widening loses counters.** With `K = 3` a predicate with 11 values gets no fact at all (Example 1). Increasing `K`
  costs more models.
- **Only singletons are used by `elim`.** Sets and intervals are computed but only used by `conv`/`sets`, which slowed
  Spacer down.
- **Input format.** The parser expects what TreehornX writes: one predicate per `declare-fun` (every declared function
  is taken to be a predicate), sorts `Int`/`Bool` only, a body that is a top-level conjunction of predicate
  applications and constraints, no `let`, no `define-fun`. Other HORN files may need a normalization step first.
- **Cost.** Each model adds one point; most of the time is spent in z3 calls. Seeding the facts with concrete
  derivations, or lowering `K`, would reduce the number of models.
- **Robustness.** If z3 left a head variable out of a model, the script would record the value 0 for it: a spurious
  point, which makes the facts weaker but keeps them sound; if 0 is already covered, the script stops with
  `AssertionError("model inside the invariant")` rather than looping. This never happened in the runs (the head
  variables are defined by equalities, so z3 always reports them).

## 12. Reproducing the examples

The five example files of this report (`counter.smt2`, `lockstep.smt2`, `packs.smt2`, `early.smt2`, `late.smt2`) are
the ones listed above. For each one:

```bash
python scripts/chc_invariants.py counter.smt2 out.smt2 --emit elim --dump counter.facts -j 1
```

The traces of § 3–§ 9 were printed by running the same functions in one process (no worker pool) and logging every
model and every change of `add_point`.
