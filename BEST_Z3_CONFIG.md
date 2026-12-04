# Best z3 configuration so far (rb insertion, postcondition check)

Program: `tests/integration/c_files/rb_safe_insert.c`, flags `-m 1 --parent parent --clean-clause --check-sat`.
Measured on 2026-11-09 and 2026-11-10, on a machine with 14 GB of RAM.

## Configuration

z3 **5.3.3** (the `z3` binary in the repository root), with these options:

```
fp.spacer.global=true
fp.spacer.max_num_contexts=50
fp.spacer.native_mbp=false
fp.spacer.gg.concretize=false
fp.spacer.eq_prop=false
```

Example command on one system file:

```bash
./z3 fp.spacer.global=true fp.spacer.max_num_contexts=50 fp.spacer.native_mbp=false \
     fp.spacer.gg.concretize=false fp.spacer.eq_prop=false FILE.smt2
```

Notes on the options:

- `fp.spacer.global=true` (global guidance) is necessary. Without it, the large cones of the rb post do not end in
  a usable time.
- `fp.spacer.max_num_contexts=50` (the default is 500) decreases the memory used by z3.
- `fp.spacer.native_mbp=false` was part of every run in this table.
- `fp.spacer.gg.concretize=false` and `fp.spacer.eq_prop=false` were tested together with z3 5.3.3. Their effect
  was not measured one at a time.

## Do not use z3 5.3.1

z3 5.3.1 (`tests/integration/solvers/z3`) can crash with `Failed to verify: found` in
`pred_transformer::frames::simplify_formulas` (spacer_context.cpp). The crash occurs after Spacer has proved the
system, so the result is lost. It occurred on cone 98 of pre `rb_struct` / post `rb_struct`. The crash depends on
the names of the variables: `--clean-clause` makes fresh names `e<n>` from one counter for the whole process, and the
binders are sorted by name. So the same cone can crash in one run and be sat when it is written alone.

## Results: query splitter, cones solved one after the other

`QuerySplitterCHCSolver` around `Z3Solver`, 133 cones. All results are sat (the function is correct).

| Run | `--pre` | `--post` | z3 5.3.1 (old options) | z3 5.3.3 (this configuration) | Peak memory 5.3.3 |
|-----|---------|----------|------------------------|-------------------------------|-------------------|
| 1 | `rb` | `rb` | 35:36, 11.3 GB | **17:22** | 9.7 GB |
| 2 | `rb` | `bst` | 6:03, 4.2 GB | **5:57** | 4.1 GB |
| 3 | `bst` | `bst` | 13:13, 2.6 GB | **13:28** | 2.75 GB |
| 4 | `rb_struct` | `rb_struct` | crash on cone 98 | **12:48** | 9.2 GB |
| 5 | `rb` | `rb_struct` | out of memory on cone 101 | **13:11** | 8.8 GB |

"Old options" are `global=true max_num_contexts=50 native_mbp=false` without `gg.concretize=false eq_prop=false`.
The new configuration helps most when the post is `rb`, `rb_struct` (runs 1, 4, 5). With post `bst` the time does
not change.

## Results: pre-split system files (pre bst / post bst, same z3 configuration)

The files are solved one after the other. The time is z3 time only. Run 3 also includes about 10 s to build the
system in Python.

| System | Files | Result | Wall time | Peak memory | Slowest file |
|--------|-------|--------|-----------|-------------|--------------|
| Run 3 (query splitter) | 133 cones | sat | 13:28 (808 s) | 2.75 GB | cones 101–104, about 27 s each |
| `rb_insert_bst_split/` | 70 | sat | 5:33 (333 s) | 3.0 GB | group 044, 27.4 s |
| `rb_insert_POST_collapsed/` | 37 | sat | **3:07 (187 s)** | 3.0 GB | group 011, 28.7 s |

The collapsed files are the fastest: 4.3 times faster than run 3 and 1.8 times faster than the 70 split files,
with the same peak memory.

## Solver binary on the command line

`resolve_binary` (`src/treehornx/analysis/chc/solvers/base.py`) now returns an absolute path. Before this change,
`--solvers-dir .` gave `Path("./z3")`, which prints as `z3`, so `subprocess` used the `z3` on `PATH` (4.16.0 in
`.venv`) and not the z3 in the repository root.
