"""Rewrites a verifier C program `void f(struct node *root)` into a callable C function
`void f(struct node *root, int key_in, struct node **out)`:

- the uninitialised `int key;` becomes the input `key_in` (the verifier's non-deterministic input),
- uninitialised pointer variables become NULL (the verifier's semantics),
- every `return;` and the end of the function store the final value of `root` into `*out`.

    python make_impl.py IN.c OUT.c
"""

import re
import sys


def main() -> None:
    source = open(sys.argv[1]).read()
    source = re.sub(
        r"void (\w+)\(struct node \*root\)", r"void \1(struct node *root, int key_in, struct node **out)", source
    )
    head, body = source.split("struct node **out)", 1)
    body = re.sub(r"^(\s*)int key;", r"\1int key = key_in;", body, flags=re.M)
    body = re.sub(r"^(\s*)struct node \*(\w+);", r"\1struct node *\2 = NULL;", body, flags=re.M)
    body = re.sub(r"\breturn;", "{ *out = root; return; }", body)
    source = head + "struct node **out)" + body
    # the closing brace of the function is the last one of the file
    end = source.rstrip().rfind("}")
    source = source[:end] + "    *out = root;\n}\n"
    open(sys.argv[2], "w").write(source)


if __name__ == "__main__":
    main()
