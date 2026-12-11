# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

TreehornX is a research prototype that verifies memory safety of C programs manipulating trees and lists. It implements
the knitted-tree / CHC method of Faella & Parlato, *Verifying Tree-Manipulating Programs via CHCs* (CAV25, extended
version in `notes/`), and adds **preconditions** expressed as symbolic data-tree automata (SDTAs) and the
**tree-shape check** of the output heap (tainting, Sec. 6 of the POPL27 draft in `.notes/`) and the **postcondition
check** of the output tree (Sec. 7, the S predicate over output states, `--post`).

## Commands

Dependencies are managed with `uv`. The project runs on PyPy 3.11 (`.python-version`), so code must stay 3.11-compatible:
no PEP 695 generics/`type` aliases, `override` comes from `typing_extensions`. Terms and clauses are pysmt formulas
(`FNode`); pysmt has no type hints, so its stubs are in `typings/pysmt` (`stubPath`): when pyright reports an unknown
pysmt member, annotate the stub. Solvers run as external processes.

```bash
uv sync                                   # install
uv run task format                        # ruff format + isort
uv run task validate                      # isort/ruff checks + pyright (strict mode)
uv run task test                          # pytest over tests/
uv run task verify                        # format + validate + coverage (what CI runs, 85% branch coverage)

uv run pytest tests/integration/test_lab_chc.py -k sll_safe_find   # single case
uv run pytest -m "not slow"                                         # skip verification runs taking minutes

uv run treehornx verify FILE.c --pre bst -m 1 -n 128                    # CLI: builds and solves the systems with z3
uv run treehornx verify FILE.c --smt2 . --no-check-sat                  # only write one SMT-LIB2 system per exit status
uv run treehornx verify FILE.c --tree-shape --pre bst --z3 ./z3         # one system: memory safety + tree shape
uv run treehornx verify FILE.c --pre bst --post bst --split 1 --prop 2  # one system: memory, tree shape, output is a bst
uv run treehornx verify FILE.c --pre rb --post rb --prop 2 --merge       # merge the cp-equivalent predicates
uv run treehornx verify FILE.c --pre bst --post bst --ignore-mem-safety --ignore-tree-shape  # assume them, check post
```

- The CLI solves with z3 only (`--check-sat` is the default, `--no-check-sat` turns it off): the binary of `--z3 PATH`,
  else the z3 on `PATH` (under `uv run`, the venv's z3 of `z3-solver` comes first). `main.make_solver` gives it
  `main.BEST_Z3_OPTIONS` (the best Spacer configuration, z3 5.3.3) when it accepts them (`accepts_options`: an older
  z3 stops on an unknown parameter), else runs it without them. `--smt2 DIR` writes the systems into DIR (`.` for
  the current folder; the value is required).
- Integration tests call the `z3`/`eld` binaries and are skipped when they are not found. Solver binaries are shipped
  under `tests/integration/solvers/` (z3, eld, golem; `config.SOLVERS_DIR`); a local `./z3` at the repository root is
  git-ignored. The solver classes (`Z3Solver`, `EldaricaSolver`, `GolemSolver`, `PortfolioSolver`) are only used by
  the tests; a `ProcessSolver` takes `solvers_dir` or an exact `binary`. `PortfolioSolver` writes the system to a
  temporary file and races golem, z3 and eldarica on it (first sat/unsat wins, the others' process groups are
  killed); golem has no timeout flag, so it is killed when the timeout expires.
- pysmt hash-conses the terms in the formula manager of its current environment (identity equality), so several
  systems can be built in one process without resetting it. A symbol name has one type in an environment (pysmt raises
  on a redefinition with another type). `tests/reset_env.py::reset_env()` (test helper, with `snapshot`/`restore` on
  pysmt's environment stack) gives a fresh environment, after which older terms are no longer equal to new ones.
- Interning: `@intern` (`treehornx/intern.py`) on a frozen dataclass makes the constructor raise and adds the
  keyword-only `X.make(field=...)`, which returns the live instance with the same fields (key = field values in
  parameter order + their types, so `True`/`1` and keyword order do not matter; weak pool; optional static
  `__intern_args__` normalizes the arguments; `reset_pool(cls)`, `pool_of(cls)`). Pyright does not see `make`:
  each class declares its signature under `TYPE_CHECKING`. Interned class: `abstract_interpretation/bottom.py::Bottom`.
- `docs/replicating_benchmarks.md` explains how to reproduce the paper benchmarks (they were produced on the `post`
  branch).
- Tree-shape tests: `tests/integration/test_tree_shape.py` (`*_shape_*` programs, each also checked memory safe;
  safe cases also assert that `finals()` has a root, so SAT is not vacuous), `test_tree_shape_pre.py` (`*_pre_shape_*`
  programs whose verdict depends on the precondition), `test_cli_tree_shape.py` (combined, `--ignore-mem-safety`); unit tests in `tests/unit/enum_models/test_taint.py` (including completeness of
  `finals()` against per-tree fixpoints) and `test_shape.py`. `TestConfig.layer = "tree_shape"` selects `TreeShape.make_system`.
- Postcondition tests: `tests/integration/test_post.py` (programs that are memory safe and build a tree, with
  `pre`/`post` pairs), `test_cli_post.py` (with the two `--ignore-*` and combined: COMBINED equals the post verdict on a memory safe
  program that builds a tree), `tests/unit/analysis/chc/test_post_symbols.py`. `TestConfig.layer = "post"` with
  `TestConfig.post` selects `Post.make_system`.
- Must-analysis tests: `tests/unit/analysis/abstract_interpretation/test_eq_const.py` (facts, `PositionFacts` and its
  canonical form, join, `with_positions`, `representatives`, `UnionFind`), `test_must_eq_const.py` (the engine on the clauses of a program: fewer arguments, no replaced
  symbol, no `x = x`, forward and backward fixpoints, backward removes more arguments), `tests/integration/test_eq_const_clauses.py` (z3 verdicts after the analysis).
- Predicate merging tests: `tests/unit/analysis/transform/test_merge.py` (coarsest partition on a hand-built system,
  merged system of a program after the eq/const analysis: fewer predicates, every premise keeps its clauses).
- ConstrTLab tests: `tests/unit/analysis/chc/test_constr_tlab.py` (printed predicates take exactly `args`, the
  symbols removed by the phases leave the clauses, the phases compose in both orders).
- Pointer liveness tests: `tests/unit/test_ptr_liveness.py` (a nil after the last read, none on the branch that
  proves it, loop exit through a trampoline, root and exit edges untouched; on every C file the original statements
  keep their order, jumps and liveness, and a second pass changes nothing).

## Pipeline

`main.py` (Typer CLI, output helpers in `tui.py`) runs:

1. **Parse** — `parser.py` lowers a restricted C subset (one `struct`, one `void f(struct NODE *root)`, top-level
   declarations, at most one dereference per statement, no field access inside expressions/conditions) via
   pycparser into `ir.py`. The IR mirrors Sec. 2 of the paper: pointer vars, data vars, pointer fields and data
   fields are four separately-numbered namespaces; the root is pointer var 0; the only branch is `IfGoto`.
   Uninitialised data vars are inputs (nondeterministic), pointer vars are nil.
   Then the CLI (`--ptr-liveness`, default on; `--no-ptr-liveness`) runs `ptr_liveness.py::nullify_dead_pointers`:
   a backward liveness fixpoint on the pointer variables (Exit reads the root) and `v := nil` on every CFG edge where
   v dies (live at or assigned by the source, dead at the target), except the root, the edges into Exit and the
   edges where v is already nil (assigned nil by the source, proved nil by the branch, or set to nil by the run of
   `:= nil` at the target, so the pass is idempotent). On an IfGoto jump the nils go into a trampoline appended at
   the end. A dead variable left on a node splits the labels (every frame keeps its nil bit, the node its last
   update): Lab labels, m = 1, AVL height insert 5507 -> 2235, rb delete 30416 -> 2288; split 1, prop 2, merge:
   AVL height pre/post z3 1405 -> 853 s, rb delete pre/post unknown -> sat (531 s). A nil just before a
   reassignment (`x := nil; x := q->right`) also helps: skipping it gives 2451 AVL height labels.
   The data variables get the same backward liveness (`liveness.py::live_data_vars`, the fixpoint
   `live_variables` is shared with `ptr_liveness.py`; uses: an assigned expression, a stored value, a data condition;
   defs: `d := e`, `d := cond`, `d := p->df`; Exit reads none), but the IR is not changed: with `--data-liveness`
   (default on, `FeatureFlags.data_liveness`, `AnalysisContext.live_data`) a kept frame gives as arguments only the
   data variables live at its pc (`AnalysisContext.lab_symbols`); a dead one stays a quantified variable of the
   label and link constraints. Sum of the arities, `--no-check-sat`: split 0 prop 0: rb insert 92667 -> 51004,
   rb delete 861626 -> 380114, AVL bal insert 698736 -> 275668, AVL height insert 915355 -> 378459; split 1, prop 2,
   merge: rb insert 18490 -> 14425, rb delete 249044 -> 145576, AVL bal 57497 -> 38193, AVL height 269438 -> 86747.
2. **Enumerate the shape** — `enum_models/LabEngine.py` (on top of the generic worklist fixpoint in
   `symbolic/SymbolicEngine.py`) computes every *label* (a node's log of frames) and every *pair*
   (parent label, child label, child index j) reachable within bounds m (allocations) and n (frames per label).
   The `symbolic` package holds what is generic: `SymbolicEngine[S, C]` over states S and child indices C,
   `Edge[S, C]` (`Pair = Edge[S, int]`; build edges with `Edge(...)`, pyright cannot infer S through the alias),
   `SymbolicTree[S, C]` (fields `edges`, `roots`, `arity`, `leaves`, the splits; it is both the single constructor argument of the engine and the result of `finals()`). The engine keeps plain sets (no interning):
   the labels are built by the environment of the run (`enum_models/enviroment.py::Env`, passed to the engines,
   the factories and `ConstraintsBuilder.env`): `env.make_label(frame=, prefix=)` and
   `env.make_tlabel(taint_node=, taint_ptr=, lab=)` keep one instance for each value (strong references, for the
   whole run) and number the instances in the order of creation (`env.get_lab_id`, `env.get_tlab_id`; a prefix and
   the `lab` of a TLab must be instances of the same environment). `CHCSystem.from_tree` sorts the labels by
   `label.builder.env.get_tlab_id`, so the predicates come out in a fixed order. **There is one label type,
   `TLab`** (`enum_models/labels.py`, with `Lab` and `ExitCode`): `lab` is a `Lab`, an immutable linked list of
   `Frame`s (equality walks the prefixes, the hash is cached). The constructors `Lab(...)`/`TLab(...)` build a
   label outside the environment: only `next_dir.predict_next_dir` does it, for a probe label that is never stored. `enum_models/frame.py` holds `Frame`/`MutableFrame`, the directions `Dir`
   (`Up | Internal | Down`) and the events `Event`. `LabEngine` is a `SymbolicEngine[TLab]`
   whose `step_int/step_up/step_down` unwrap `.lab`, run the Lab steps (`step_int_lab`, `step_up_lab`,
   `step_down_lab`, on `Lab`) and wrap the results with `untainted` (⊥ node, no trail). The taints stay empty unless
   the check is tree-shape or post. `enum_models` is a single flat package (no subpackages; its `__init__` re-exports nothing, import the modules directly); the tainting helpers are at the end of `enum_models/helpers.py`. Internal transitions use the private
   `_TransitionDirection` (`_Up | _Internal | _Down[C]`). The engine takes one internal step at a time; the
   subclasses can chain them in their `step_int` (`LabEngine(consume_internal_steps=True)` returns only the labels
   with no internal step left, default False; `TaintingEngine.step_int` already loops to a local fixpoint). `steppable` holds the states and edges on which a step
   was taken; `finals()` is a least fixpoint over the saturated edges (no step taken on the edge or its states),
   computed bottom-up from the leaves in linear time (`SymbolicTree.filter_edges`): a state is final when it is a
   leaf or every child index has a saturated edge to a final child. The engine keeps the sets `roots` and `leaves`,
   started from the input tree; a transition adds its new state to the set of its old state (no `is_root`/`is_leaf`
   hooks). Then a DFS from the final roots keeps
   the saturated edges to final children. Infinite trees (a label paired with itself while the lace walks down a
   list) are dropped: their clauses have no base case, so they cannot change the verdict.
   Initial labels/pairs come from `enum_models/initial.py` (CHC I/II: `start_labels` and `backbone_labels`
   return untainted TLabs, `initial_pairs` edges of TLabs, `untainted(lab, env)`; `start_labels` takes
   `LabEngine.predict_next_dir` as an argument, so `initial.py` does not import `next_dir.py`; `labels.py` imports
   no environment, because `enviroment.py` imports it), step predicates of Appendix C are methods
   `step_*_{int,ext,down}`, auxiliary predicates (`points_here`, `stop_rewind`, `rewind_target`, …) live in
   `enum_models/helpers.py`.
3. **Data constraints** — `analysis/chc/Lab/system.py::build_lab` keeps the final labels and pairs (`LabCHC.tree` is a
   `SymbolicTree[TLab]`) and `LabCHC.builder`, a `ConstraintsBuilder` without automata. `analysis/constr/ConstraintsBuilder.py`
   makes every constraint (Lab, pre, post). The data of a label are the symbols `v<id>_<frame>`, `f<id>_<frame>` of
   its kept frames (`kept_frames`, `data_syms`). Lab constraints: `label_constraints` (every step reaching a frame of
   the label: ψ_internal for internal steps, the field copy from the frame below for external steps, CHC II for the
   root, cached per (label, role)) and `consistency_constraint` (data variables equal on the frames of a parent and
   child linked in the lace). `builder.with_automata(pre=ctx, not_post=...)` adds the automata (`pre: PreSymbols`,
   `post: PostSymbols`) and shares the cache; `pre_constraints`/`pre_consistency` and
   `post_constraints`/`post_consistency` read them.
4. **ConstrTLab and the preprocessing phases** (`analysis/constr/`). A `ConstrTLab` is a TLab with its constraints;
   it is the only interface the systems read from a node: `symbols()`/`args(role)`/`arg_types()` (the predicate
   arguments), `constraints(role)`, the static `ConstrTLab.consistency_constraints(parent, child, j)` (parent with
   the role `Parent()`, child with `Child(j)`) and `rename(expr, role)` (an expression on the TLab's symbols, on the label's arguments; used for the
   post error). `ConstrTLab(tlab, builder)` holds all the constraints of the TLab: `label_constraints` and
   `consistency_constraint` of its Lab label and, when `builder.post` (the negated postcondition) is set, the A¬post
   states and S1–S4 (step 8). Each phase is a function `SymbolicTree[ConstrTLab] -> SymbolicTree[ConstrTLab]`
   that builds, from every label and the result of its analysis, a new label that changes the constraints
   (`phases.py`, `map_tree` rebuilds a tree):
   - `lift(tree, builder)`: the TLabs with their constraints.
   - `pre_phase(tree)` → `PreConstrTLab(label)`: the precondition SDTA of `builder.pre` as data. An input node
     (`label[1].active`) gets `pre_n_X` and, for each input child field j (`active_child[j]`, not the parent field),
     `pre_s<j>_X` (`constr/pre.py::PreSymbols`, `symbols.py::PreNodeState`/`PreSlotState`); constraints ψ (frame-1 fields, through
     `label.rename`; nil for a non-input child) and, at a root, ψ_F (or `accept_empty` for an empty input);
     consistency `pre_s<j> = child's pre_n`. Without `--pre` the phase is not applied (every input accepted).
   - The must analysis of equalities and constants no longer runs on the tree: it runs on the clauses of
     `analysis/commons/clause.py` (`MustEqConstEngine`, see Repository notes), with `--prop`.
   `main.py` no longer builds the ConstrTLab tree nor calls `CHCSystem.from_tree` (the tests of `config.py` still
   do): `run_check` splits the TLab tree (`--split`), then for each part, in its own pysmt environment
   (`fresh_pysmt_env`, push/pop), builds an `AnalysisContext` (pre for `--pre`, A¬post for `--post`, the error
   functions of the check; `verify` takes the automata as factories `PRE[name]`/`POST[name]` so that they are built
   in that environment), the clauses `clauses_from_tree`, `MustEqConstEngine(..., backward=prop == 2).outputs()`
   when `--prop` > 0, and `CHCSystem` of their formulas (`main.clause_system`).
5. **Bottom-up run (the whole system)** — `analysis/chc/pre/runner.py::BotUpAutomataRunner` (over `ConstrTLab`)
   attaches a predicate `<name><id>` to every label; **its arguments are exactly `label.args(role)` plus the error
   flag `e`**, and nothing rewrites the clauses afterwards (no clause cleaning). Clauses carry `label.constraints`
   of every node and `ConstrTLab.consistency_constraints` with its children, so there are no Lab predicates and no
   clauses for the steps of the lace. The children are collected one at a time: `<name><id>_<N>` holds the parent's
   args and the error flag accumulated so far (`pre_p_e<N>`); `<name><id>` follows from `<name><id>_<k+m>`. The
   automata are in the labels (step 4), not in the runner. Subclasses: `pre/MemoryRunner.py` (exit codes, with
   `label_exit`), `TreeShape/TreeShapeRunner.py`, `Post/PostRunner.py`. `is_error(label, role)` may read the
   node's args (through `label.rename`); `is_pair_error(parent, child, j)` (false by default) is ORed into the
   parent's accumulated flag in `collect_clause`. Builders: `pre.memory_tree`, `TreeShape.tree_shape_tree`,
   `Post.post_tree` (the ConstrTLab trees) and `make_system` of each package.
   Automata are in `analysis/chc/sdta/SDTAContext.py` + `psi.py` (`bst`, `bst_strict`, `sll_sorted`, `sll_sorted_strict`,
   `avl`, `rb`). The ψ functions hard-code the field names (`next`, `left`, `right`, `data`), so input programs
   must use them.
6. **Solve** — the terms are pysmt formulas, built with `from pysmt import shortcuts as ps` (`ps.Plus`,
   `ps.EqualsOrIff`, `ps.Int`, `ps.Max`, …; types `INT`/`BOOL` of `pysmt.typing`). pysmt has no integer `div`/`mod`, so
   the C operators `/` and `%` are rejected (`ConstraintsBuilder._BINARY_OPS`). The symbols of a node are pysmt symbols
   built by the functions of `analysis/constraints/symbols.py` (`local`, `field`, `pre_state`, …, `error`), one per
   kind of argument; `with_role` replaces the role prefix of a symbol's name. A predicate is a pysmt function symbol (`FunctionType(BOOL, types)`), an application
   `ps.Function`, a clause the formula `body → head` (`analysis/chc/system.py::clause`, head `FALSE()` for a query);
   `CHCSystem` prints a `HORN` script declaring only the predicates used, each clause under a `forall` of its free
   non-predicate symbols. Substitution and simplification are pysmt's `FNode.substitute`/`FNode.simplify`, the
   conjuncts `pysmt.rewritings.conjunctive_partition` (`commons.non_trivial_conjuncts`). `analysis/chc/solvers` pipes the
   script into `z3 -in` (`Z3Solver`) or `eld -in` (`EldaricaSolver`) and returns `Status` SAT/UNSAT/UNKNOWN.
   **sat = safe, unsat = an error is reachable.** The exit statuses (ERR, OOM, LABEL_OVERFLOW) that no final label
   reaches are reported as "trivially" safe without calling a solver.
   **Combined check (default, check `COMBINED`, `main.run_combined`)**: one system whose label error is
   `errors.combined_label_error` (a memory error of every exit status, or a shape error, or with `--post` the post
   error) and whose edge error is `shape_edge_error`. Without `--tree-shape`/`--post` it is the memory error alone,
   on the Lab tree, not built when no exit status is reached. With them it is on the tainting of all the runs (the
   runs ending in ERR, OOM or label overflow are kept): the post error of a run that is not memory safe or not a tree
   has no meaning, but that run raises the memory or shape error anyway, so COMBINED is sat iff the separate checks
   all are (checked on the 130 test cases). Cost (split 1, `--prop 2`, z3 5.3.3): about the post system alone; rb
   insert 107 s vs 143 s for the three separate checks, AVL insert 153 s vs 199 s.
   **`--ignore-mem-safety`, `--ignore-tree-shape`** (they replace `--separate`): assume a property instead of
   checking it, still one system. `--ignore-mem-safety`: `main.without_memory_errors` drops the final Lab labels
   ending in ERR, OOM or label overflow, their pairs and their cones (`main.pruned`, then `filter_edges`), before
   the tainting, and the memory error leaves the label error (no system without `--tree-shape`/`--post`).
   `--ignore-tree-shape` (needs `--post`, excludes `--tree-shape`): `main.without_shape_errors` drops the tainted
   labels with `label_errors`, the pairs with `pair_errors` and their cones, and the shape errors leave the system
   (`combined_label_error(shape=False)`, `no_edge_error`).
7. **Tree shape (`--tree-shape`)** — the shape errors of the taints. Steps:
   - `enum_models/TaintingEngine.py` (a `SymbolicEngine[TLab]`) starts from the final (untainted) TLabs of
     `LabEngine` and saturates Rules 1–5 of POPL27 Fig. 5: `step_int` = T5 (a trail
     ending on the node, via `points_here`, taints it) + T3 (a tainted node seeds a ⊤ trail at the last
     ⟨pf := p⟩ of each field), `step_down` = T2 (structural child) + T4 down, `step_up` = T4 up; T1 seeds
     `taint_ptr[(ROOT, last frame)] = ⊤+` on the end-of-lace label at initialisation. Taints are `BoolPlus`
     (⊥ < ⊤ < ⊤+, merged by join; hashed by value so the systems come out in a fixed order); `TaintPtr` stores only
     non-⊥ keys `(p, frame)`. A step returns None when nothing changes.
   - `finals()` is the generic one (step 2): the labels and pairs on which no step changes the taints, composing
     a tree from the `is_initial` roots. Each child slot is satisfied independently; this is exact because a step
     through slot j excludes the other edges of slot j from the propagation of the new parent
     (`SymbolicEngine._excluded_child`) and steps only join taints.
   - `enum_models/shape.py` reads the violations off the taints (`ShapeError`, POPL27 Fig. 9): `label_errors` (two trails
     ending on a node, a trail ending on a freed node, trails merging, a self-loop) and `pair_errors` (a trail
     landing on a seed, a structural child that is also a trail end or was freed).
   - `analysis/chc/TreeShape/`: `tree_shape_from_lab`/`build_tree_shape` (taints on top of `build_lab`),
     `tree_shape_tree` (ConstrTLab tree, with `pre_phase`), `TreeShapeRunner` (predicates `TreeShape<id>`,
     `is_error` = shape errors of `label.tlab`, `is_pair_error` = shape errors of the pair), `make_system`.
8. **Postcondition (`--post NAME`)** — with `--ignore-tree-shape` the system assumes the tree shape (no shape
   errors in it). `NAME` is the positive property; `main.POST` maps it to the negated automaton A¬post
   (`not_*_ctx`; rb has none, `rb_struct` checks the red-black structure without the bst order).
   `ConstrTLab` with `builder.post` carries the states of A¬post as data (`analysis/constr/post.py::PostSymbols`): `post_n`
   for an output node (tainted and active),
   `post_s<j>` for each structural child (`enum_models/helpers.py::child_is_struct`), `post_t<p>_<i>` for each key of
   `taint_ptr`. Constraints: S1 (a trail ending on the node carries its state) and S4 (ψ of A¬post on the final
   data fields and the child states: slot, trail of the final ⟨pf := p⟩, or nil) in `ConstraintsBuilder.post_constraints`; S2
   (the two keys of each trail jump, `TaintingEngine.py::links_up`/`links_down`) and S3 (slot = child's node state)
   in `post_consistency`. `Post/PostRunner.py::PostRunner`: the error is ψ_F at the output root (the ⊤+ trail of p̂ ends
   on it, SQ1, through `label.rename`) or `accept_empty_post` (false) on an empty output (SQ2). States flowing
   between subtrees pass through the args of the common ancestor, kept in all its chain predicates.

`feature_flags.py::FeatureFlags` changes the size/shape of the systems, not their meaning: `split` (`--split L`,
`SymbolicTree.split` before building each system: 1 one system per maximal body, 2 per body, 3 per root; solved one
by one, sat iff all sat, `--smt2 DIR` writes `DIR/<function>_<check>_split<L>/` with an `index.csv`), `prune_pairs`
(`--prune-pairs`, yices2 on the Lab pairs, `Lab/prune.py`; ignored by the current pipeline), `prop` (`--prop L`:
`MustEqConstEngine` on the clauses, 0 none, 1 forward, 2 forward and backward; default 0) and `merge` (`--merge`:
`merge_predicates` after the must analysis, in `main.clause_system`; default off) and `slice` (`--slice`: `analysis/transform/slice.py::slice_arguments` after the must analysis and
before the merge: removes the argument positions that are not needed (`normalize` first replaces the variables joined
by copies `x = y` by one representative per clause and drops the copies; arguments must be variables or constants, the
must analysis puts constants in heads and premises; free positions = greatest fixpoint, needed = least fixpoint from
guards, definitions, needed head arguments, variables with two sources and constant premise arguments) and the
definitions of the variables that do not matter; it only removes, so a sat sliced system means a sat original one;
default off). Split 1, prop 2, merge, ptr liveness, z3 5.3.3: slice alone vs data liveness alone,
sum of arities rb insert 7089 vs 14425 (z3 31 vs 52 s), AVL bal 18475 vs 38193 (37 vs 100 s), AVL height 36856 vs
86747 (85 vs 186 s), rb delete 74108 vs 145576 (z3 344 vs 443 s). It misses 26-35% of the dead data variables on
rb/AVL (a dead value passed to a child and back is a join of two derived values). `--slice --data-liveness`, all 8
sat: rb delete z3 330 s (slowest system 107 s, analysis 122 s, wall 464 s), rb insert 31 s, AVL bal 39 s, AVL height
73 s. rb delete is sensitive to z3: before `normalize` (same removed positions, copies kept) slice alone was unknown
(system 140 > 1356 s, 6.5 s after `normalize`), and with the shipped z3 5.3.1 system 62 of the full set-up runs
> 1542 s (6 s with 5.3.3). The worktrees have no `./z3`: pass `--z3` to `scripts/benchmark.py`. There is no clause
cleaning (`--clean-clause` was removed) and no `--late-constraints`: the clause encoding puts the constraints of a node
on its complete predicate only.

Conventions: positions inside a label are **1-based** like the paper (`sigma[1]` is the first frame,
`sigma[len(sigma)]` the top one); `σ`/`τ` naming follows the paper (σ sends the lace, τ receives the new frame). Child
indices `j` are 0-based, auxiliary (allocation) children are `j ∈ [k, k+m)`. In clauses the place of a node is its
`Role = Parent | Child(j)` (`analysis/chc/symbols.py`): every function that builds constraints or variables takes an
optional `role`, and `prefix_of(role)` names the symbols `p_…` (parent), `c<j>_…` (j-th child) or bare (None).

## How the implementation differs from CAV25

The paper defines a *single* predicate `Lab(σ)` over the full data signature and lets the CHC solver discover
everything. The implementation follows the paper's "Efficient Implementation" future-work idea instead:

- **Shape is enumerated, data is solved.** All finite-domain frame fields (`active`, `pc`, `upd`, `isnil`, `event`,
  `active_child`, `prev`, `next`) are computed explicitly in Python; only data variables and data fields go to the
  solver. Each enumerated label gets its own predicate (case splitting), so `Ψ_Internal/Ψ_Up/Ψ_Down` reduce to
  equalities over data symbols.
- **Labels have no `avail` / fixed length n+1.** A label is an immutable linked list of frames (`enum_models/labels.py`,
  prefix + top frame), so `len(σ, i)` and the `σ^{<i}` shorthand become `label.prefix` / `label.cut(i)`.
- **`prev`/`next` store only a direction** (`Up | Internal | Down(j)`, `enum_models/frame.py`), not `Dir × index`. The linked
  frame is recovered by counting (`down_links`/`up_links`/`linked_frames` in `helpers.py`), which is sound because a
  frame either steps internally or sends the lace out, never both.
- **`next` is predicted, not guessed.** The paper leaves `next` nondeterministic until the following frame fixes it;
  here `next_dir.py::predict_next_dir` computes it when the frame is created, and every `step_*` takes it as
  `expected_next_dir` and only tries the matching case. "Leadership" checks on pairs (`parent_leadership`,
  `child_leadership`) replace the paper's `consistent_child` check; `LabEngine.consistent` always returns True.
- **Data conditions are not evaluated during enumeration.** `if (data-cond)` takes both branches
  (`step_local_branch_int`) and the CHC clause adds the guard; `d := e`, `p->df := x`, `x := p->df` only advance the
  pc in the shape and are expressed in `psi_internal`.
- **No clauses for the steps of the lace.** CHC I–V are not emitted: the steps of a label become its
  `label_constraints`, the links between nodes the consistency constraints, and both are conjoined in the
  bottom-up automaton clauses over complete backbone trees. Frames strictly inside a chain of internal steps are
  dropped from the predicate's arguments (`ConstraintsBuilder.kept_frames`) and only occur as quantified variables.
- **Only labels on which no step is possible are kept** (`SymbolicEngine.finals`), and the query CHC VI is
  issued on the root of the automaton run (with the trivial automaton when there is no precondition).
- **Event set extended** (`enum_models/frame.py`, rationale in `FORMULAS_UPDATES.md`, in Italian): `FieldHere(pfield)`
  (⟨pfield := here⟩) disambiguates `p->pfield := q` when q already points to the current node; `LOF` marks label
  overflow; `Rewind(i)`/`RwdSpec(i, p)` are the paper's `rwd_i`/`rwd_{i,p}`. `step_assgn_to_field`,
  `is_pfield_*` and `step_assgn_from_field` follow the corrected formulas there (including setting `isnil_p = false`
  when `p := q->pfield` moves down to an implicit child, where the paper would copy the default).
- **Data model.** The paper assumes a single data field `val : D`; the IR supports any number of `int`/`bool` data
  fields and variables. `bool` heap conditions (`b = (p == q)`) and `p->pf == NULL` tests are first-class
  statements rather than being reduced to `p = q` via auxiliary variables.
- **No MemSafety loop.** The CLI checks one `(m, n)` (defaults m=0, n=128 — far above the paper's typical n ≤ 10)
  and reports each exit status separately; it does not increment m/n. Flags `-c`, `--partial-correctness`,
  `--interactive-check-sat` and the dependency-graph options are accepted but ignored.
- **Preconditions** (beyond CAV25, sketched in its Sec. 7): the SDTA reads only the first frame of each input node
  (`is_input_node` = `label[1].active`); non-input/auxiliary nodes get the nil state; the query fires when the root's
  state is accepting (`psiF`, a constraint of the root in `PreConstrTLab`) and the propagated error flag is true.
  An empty input tree is accepted by default (`accept_empty`).
- **Parent field** (`--parent FIELD`, `ir.NodeStruct.parent_field`): the field is nil in every input node
  (`enum_models/labels.py::input_shapes`) and is left out of the children given to ψ, in the precondition runner
  (`PreConstrTLab.input_slots`) and in the postcondition (`analysis/constr/post.py::_post_psi`). The tainting skips it too
  (`TaintingEngine.child_fields`): it seeds no trail (T3) and has no structural child (T2), so writes to it are
  never tree-shape errors, and A¬post never reads it (`AnalysisContext.child_fields`). Between 6fbc785 and the
  combined check both included it, and rb insert got 16/36 false tree-shape errors.
- **Tainting** (POPL27 Sec. 6, which defines it as CHCs C_T over a single predicate T) is enumerated like the shape:
  - Rule 4 does not walk the lace frame by frame: like the CAV25 rewind, the trail of p at (σ, i2) jumps to
    `i_upd = last_upd(σ, i2, p)` and continues on the frame linked to σ^{i_upd} by its **prev** link
    (`TaintingEngine.jumps_up`/`jumps_down`), so `taint_ptr` marks only the ends of the jumps.
  - Rule 5 ends a trail with `points_here`, not the paper's `ptr_here`.
  - Every step propagates all it can at once; consistency between labels is not checked (`consistent` is True).
  - TQ2 (a trail walking through another trail's seed) is replaced by the three places where two trails of the same
    pointer can merge under jumps: two entries leaving a label through the same `last_upd` frame, a jump landing on a
    seed, the T1 seed on a field seed (rationale in the `shape.py` docstring). TQ4's ⟨pf := here⟩ is never produced.
  - `free p` sets every pointer variable on the freed node to nil, so a dangling pointer *variable* cannot be
    expressed; dangling-pointer tests must go through a field.

## Repository notes

- `src/treehornx/analysis/` is the parent package of the analyses: `chc` (the CHC encoding described above), `commons`
  (`ConstrTLab`, `symbol_generator`), `constraints`, `engines` (the generic symbolic engine and tree) and
  `abstract_interpretation`. The terms are pysmt formulas (no in-house term package).
- `analysis/commons/clause.py` is the new encoding (predicates (TLab, slot), `Predicate`, `Clause`, `clauses_from_tree`,
  `AnalysisContext`); `main.py` builds its systems with it (step 4). The arguments of a predicate are pre, lab, post, then the
  error flag e (e last: ~6% less z3 work on rb than e after pre). `Predicate` and `Clause` take `classes` (sets of equal
  symbols) and `constants`: the symbols, the quantified ones included, are replaced by their representative
  (`eq_const.py::representatives`: first argument, else first by name) or constant, the replaced arguments leave the
  predicate, and the trivial conjuncts (`x = x`) are removed. The predicate names are `THX<tlab id>_<slot|c>`, so two
  systems with other argument types (two programs, or a system before and after the analysis) need two pysmt
  environments.
- `abstract_interpretation/ClauseMustEngine.py::ClauseMustEngine[F]`: least fixpoints on the clauses, with worklists
  on the predicates; the value of P is F on the positions of `P.arguments()`. Forward: `post(c) = alpha(body(c),
  head terms)`, the body being the constraints and `gamma` of the forward values of the premises; `forward[P]` is
  the join over the clauses with head P. Backward (`backward=True`, default): `pre(c, i) = alpha(body(c) and
  gamma(backward[head]), terms of premise i)` (the other premises keep their forward values; a query has no head
  part); `backward[P]` is the join over the places where P is a premise, started from the premises of the queries.
  It moves the node constraints of the last-edge clause down to the chain predicates (s, j). `values()` is the
  backward result. `post`/`pre` call `transfer(c, premises, head, terms)` (default `alpha(body, terms)`), which a
  subclass may replace by a faster computation of the same value. Subclass `MustEqConstEngine` (facts
  `eq_const.py::PositionFacts`, canonical tuples `reps`/`values`, so equal facts are equal tuples): `transfer` reads
  the facts of a clause's constraints once (`clause_facts`) and adds the premise/head facts to a copy as unions
  (`with_positions`), without building formulas; `outputs()` drops the predicates at `BOTTOM` and the clauses whose
  body facts clash, and gives every predicate and clause its classes and constants. `utils/union_find.py::UnionFind`
  is a dict-based union-find (path halving, `copy`), not networkx. Substitution: pysmt's `FNode.substitute` checks
  the whole mapping at each call, so `Clause` looks up symbol arguments in the mapping and
  `commons.substituted_conjuncts` substitutes all the constraints in one conjunction; `Predicate.arguments(role)` is
  cached.
- `analysis/transform/` holds transformations that keep the satisfiability, on `horn.py::HornClause` (head
  application or None, premises, constraints; `HornClause.of(Clause)`, `to_formula()`), which does not know the TLabs.
  `merge.py::merge_predicates` merges the cp-equivalent predicates (arXiv:1608.02807, Sec. 4.3, Theorem 4.1): the
  coarsest partition is refined from the argument types by (classes of the premises, body id) of each clause; the body
  id (`SyntacticBodies`) is equality of the head/premise arguments and the set of constraints after renaming the
  symbols by first occurrence. The clauses of the non-representatives are removed and the premises renamed. It runs
  after `MustEqConstEngine(...).outputs()` (`[HornClause.of(c) for c in ...]`), with `--merge`.
  Split 1, z3: rb insert pre/post rb 7801 → 5580 predicates, ~1 s; AVL insert bal 4702 → 2709, 42/42 sat (41/42
  without). Tried in the `pred-merge` worktree and not kept: SMT body equivalence (z3 qe/qe-light + Xor check, same
  partition on rb, 30–300 s), redundant argument filtering, unfolding (no z3 gain), the query-answer transformation
  (5–8x slower).
- `notes/predicates.md` (+ `notes/rsc/*.png`) is the reference list of the paper's predicates/formulas the engine
  implements; consult it alongside the PDF when touching a `step_*` method.
- The entry points are `analysis/chc/Lab/system.py::build_lab` and the `make_system` of `analysis/chc/pre`,
  `TreeShape` and `Post` (the old `KnittedTrees` wrapper of `enum_models/__init__.py` was removed).
- The repo root contains large generated artifacts (`*.smt2`, `*.log`, `prolog.horn`, `smt/`, `.profile/`); don't read
  them whole and don't commit them.
