#!/bin/sh
# Builds the harness with AddressSanitizer/UBSan and runs the exhaustive and random tests of rb_delete.
#   scripts/rb_delete_test/run.sh [MAX_NODES] [SEQUENCES]
set -e
here=$(dirname "$0")
build=${BUILD:-$here/build}
mkdir -p "$build"
python3 "$here/make_impl.py" "$here/../../tests/integration/c_files/rb_safe_delete.c" "$build/impl_delete.c"
cc -std=c11 -g -O1 -Wall -Wextra -Werror -fsanitize=address,undefined -fno-sanitize-recover=all \
    -o "$build/harness" "$here/harness.c" "$build/impl_delete.c"
python3 "$here/gen_trees.py" "${1:-14}" > "$build/trees.txt"
"$build/harness" exhaustive "$build/trees.txt"
for seed in 1 2 3 4 5 6 7 8; do
    "$build/harness" random "$seed" "${2:-500}"
done
