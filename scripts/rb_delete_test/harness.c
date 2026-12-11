/*
 * Tests rb_delete (impl_delete.c, generated from tests/integration/c_files/rb_safe_delete.c by make_impl.py).
 *
 *   harness exhaustive TREES_FILE   every tree of the file, every key 1..2n+1 (present: even, absent: odd)
 *   harness random SEED SEQUENCES   random insert/delete sequences, the deletes checked against a reference set
 *
 * Before each delete the parent fields are set to NULL (the verifier's precondition) or, in a second run of the
 * exhaustive mode and in half of the random deletes, to random nodes of the tree (the program must not read a
 * parent field it did not write).  After each delete the output must be a red-black tree (strict bst order, black
 * root, no red node with a red child, same black height on every path) holding the old keys minus `key`, made of
 * distinct old nodes (no node reachable twice), with exactly one node freed when the key was present.  Use-after-free,
 * NULL dereferences and leaks are caught by AddressSanitizer/LeakSanitizer.
 */
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct node {
    int data;
    bool red;
    struct node *left;
    struct node *right;
    struct node *parent;
};

void rb_delete(struct node *root, int key_in, struct node **out);

static long checks = 0;

static void fail(const char *what, const char *tree, int key) {
    fprintf(stderr, "FAIL: %s (tree %s, key %d)\n", what, tree ? tree : "-", key);
    exit(1);
}

/* ---- tree helpers ---- */

static struct node *new_node(int data, bool red) {
    struct node *n = malloc(sizeof(struct node));
    n->data = data;
    n->red = red;
    n->left = n->right = n->parent = NULL;
    return n;
}

static void free_tree(struct node *t) {
    if (t == NULL)
        return;
    free_tree(t->left);
    free_tree(t->right);
    free(t);
}

static int collect(struct node *t, struct node **nodes, int count) {
    if (t == NULL)
        return count;
    count = collect(t->left, nodes, count);
    nodes[count++] = t;
    return collect(t->right, nodes, count);
}

static int cmp_ptr(const void *a, const void *b) {
    const struct node *x = *(struct node *const *)a, *y = *(struct node *const *)b;
    return (x > y) - (x < y);
}

/* parent fields: NULL, or random nodes of the tree */
static void scramble_parents(struct node **nodes, int count, bool random_parents) {
    for (int i = 0; i < count; i++)
        nodes[i]->parent = (random_parents && count > 0) ? nodes[rand() % count] : NULL;
}

/* black height of t, or -1 when t breaks the red-black structure */
static int rb_check(struct node *t) {
    if (t == NULL)
        return 0;
    if (t->red) {
        if ((t->left && t->left->red) || (t->right && t->right->red))
            return -1;
    }
    int l = rb_check(t->left), r = rb_check(t->right);
    if (l < 0 || r < 0 || l != r)
        return -1;
    return l + (t->red ? 0 : 1);
}

/* in-order keys of t into keys[], checking that no node is reached twice (sorted[] = the old nodes) */
static int walk(struct node *t, int *keys, int count, struct node **sorted, bool *seen, int n_old, const char *tree,
                int key) {
    if (t == NULL)
        return count;
    struct node **found = bsearch(&t, sorted, n_old, sizeof(struct node *), cmp_ptr);
    if (found == NULL)
        fail("output node is not an old node", tree, key);
    if (seen[found - sorted])
        fail("node reached twice (not a tree)", tree, key);
    seen[found - sorted] = true;
    if (count > n_old)
        fail("too many nodes", tree, key);
    count = walk(t->left, keys, count, sorted, seen, n_old, tree, key);
    keys[count++] = t->data;
    return walk(t->right, keys, count, sorted, seen, n_old, tree, key);
}

/* runs rb_delete(key) on the tree of nodes[0..n) (in-order) and checks the result; frees the output tree */
static void delete_and_check(struct node *root, struct node **nodes, int n, int key, bool random_parents,
                             const char *tree) {
    int *old_keys = malloc(sizeof(int) * (n + 1));
    int *keys = malloc(sizeof(int) * (n + 1));
    struct node **sorted = malloc(sizeof(struct node *) * (n + 1));
    bool *seen = calloc(n + 1, sizeof(bool));
    bool present = false;
    for (int i = 0; i < n; i++) {
        old_keys[i] = nodes[i]->data;
        present |= old_keys[i] == key;
    }
    memcpy(sorted, nodes, sizeof(struct node *) * n);
    qsort(sorted, n, sizeof(struct node *), cmp_ptr);
    scramble_parents(nodes, n, random_parents);

    struct node *out = (struct node *)0x1; /* overwritten by rb_delete */
    rb_delete(root, key, &out);

    int count = walk(out, keys, 0, sorted, seen, n, tree, key);
    /* expected keys: the old ones minus key */
    int expected = 0;
    for (int i = 0; i < n; i++) {
        if (old_keys[i] == key)
            continue;
        if (expected >= count || keys[expected] != old_keys[i])
            fail("wrong keys (order or content)", tree, key);
        expected++;
    }
    if (count != expected)
        fail("wrong number of nodes", tree, key);
    if (count != (present ? n - 1 : n))
        fail("a node was lost or not removed", tree, key);
    if (out != NULL && out->red)
        fail("red root", tree, key);
    if (rb_check(out) < 0)
        fail("red-black structure broken", tree, key);
    if (!present && out != root)
        fail("absent key changed the root", tree, key);
    checks++;
    free_tree(out); /* frees every remaining node: a node neither freed nor kept is a leak */
    free(old_keys);
    free(keys);
    free(sorted);
    free(seen);
}

/* ---- exhaustive mode ---- */

static const char *cursor;

static struct node *parse(int *next_key) {
    char c = *cursor++;
    if (c == '.')
        return NULL;
    struct node *n = new_node(0, c == 'R');
    n->left = parse(next_key);
    n->data = *next_key;
    *next_key += 2;
    n->right = parse(next_key);
    return n;
}

static void exhaustive(const char *path) {
    FILE *f = fopen(path, "r");
    if (f == NULL) {
        perror(path);
        exit(2);
    }
    char line[4096];
    long trees = 0;
    while (fgets(line, sizeof line, f)) {
        line[strcspn(line, "\n")] = 0;
        trees++;
        int n = 0;
        for (char *p = line; *p; p++)
            n += *p != '.';
        for (int mode = 0; mode < 2; mode++) {
            for (int key = 0; key <= 2 * n + 2; key++) {
                int next_key = 2;
                cursor = line;
                struct node *root = parse(&next_key);
                struct node **nodes = malloc(sizeof(struct node *) * (n + 1));
                collect(root, nodes, 0);
                delete_and_check(root, nodes, n, key, mode == 1, line);
                free(nodes);
            }
        }
    }
    fclose(f);
    printf("exhaustive: %ld trees, %ld deletes checked\n", trees, checks);
}

/* ---- random mode: insert by a reference rb insertion, delete by rb_delete ---- */

static struct node *rotate(struct node *t, bool left) {
    struct node *c = left ? t->right : t->left;
    if (left) {
        t->right = c->left;
        c->left = t;
    } else {
        t->left = c->right;
        c->right = t;
    }
    return c;
}

/* left-leaning-free recursive insertion (Okasaki's balance), the result has a black root */
static struct node *balance(struct node *t) {
    if (t->red)
        return t;
    struct node *l = t->left, *r = t->right;
    struct node *x = NULL;
    if (l && l->red && l->left && l->left->red)
        x = rotate(t, false);
    else if (l && l->red && l->right && l->right->red) {
        t->left = rotate(l, true);
        x = rotate(t, false);
    } else if (r && r->red && r->right && r->right->red)
        x = rotate(t, true);
    else if (r && r->red && r->left && r->left->red) {
        t->right = rotate(r, false);
        x = rotate(t, true);
    }
    if (x == NULL)
        return t;
    x->red = true;
    x->left->red = false;
    x->right->red = false;
    return x;
}

static struct node *ins(struct node *t, int key) {
    if (t == NULL)
        return new_node(key, true);
    if (key < t->data)
        t->left = ins(t->left, key);
    else if (key > t->data)
        t->right = ins(t->right, key);
    return balance(t);
}

static void random_mode(unsigned seed, int sequences) {
    srand(seed);
    long deletes = 0, present_deletes = 0, max_size = 0;
    for (int s = 0; s < sequences; s++) {
        int range = 4 + rand() % (s % 4 == 0 ? 2000 : 60);
        int ops = 1 + rand() % 600;
        bool *in = calloc(range, sizeof(bool));
        struct node *root = NULL;
        int size = 0;
        for (int o = 0; o < ops; o++) {
            int key = rand() % range;
            if (rand() % 100 < 55) {
                root = ins(root, key);
                root->red = false;
                if (!in[key])
                    size++;
                in[key] = true;
                if (rb_check(root) < 0)
                    fail("reference insert broke the tree", NULL, key);
            } else {
                struct node **nodes = malloc(sizeof(struct node *) * (size + 1));
                if (collect(root, nodes, 0) != size)
                    fail("size mismatch", NULL, key);
                struct node *out = NULL;
                scramble_parents(nodes, size, rand() % 2);
                rb_delete(root, key, &out);
                deletes++;
                if (in[key]) {
                    present_deletes++;
                    in[key] = false;
                    size--;
                }
                /* check the output against the reference set */
                struct node **after = malloc(sizeof(struct node *) * (size + 1));
                int count = collect(out, after, 0);
                if (count != size)
                    fail("random: wrong number of nodes", NULL, key);
                int j = 0;
                for (int i = 0; i < range; i++)
                    if (in[i]) {
                        if (after[j]->data != i)
                            fail("random: wrong keys", NULL, key);
                        j++;
                    }
                /* distinct nodes */
                qsort(after, count, sizeof(struct node *), cmp_ptr);
                for (int i = 1; i < count; i++)
                    if (after[i] == after[i - 1])
                        fail("random: node reached twice", NULL, key);
                if (out && out->red)
                    fail("random: red root", NULL, key);
                if (rb_check(out) < 0)
                    fail("random: red-black structure broken", NULL, key);
                checks++;
                root = out;
                free(after);
                free(nodes);
            }
            if (size > max_size)
                max_size = size;
        }
        free_tree(root);
        free(in);
    }
    printf("random: %d sequences, %ld deletes checked (%ld of a present key), largest tree %ld nodes\n", sequences,
           deletes, present_deletes, max_size);
}

int main(int argc, char **argv) {
    if (argc == 3 && strcmp(argv[1], "exhaustive") == 0)
        exhaustive(argv[2]);
    else if (argc == 4 && strcmp(argv[1], "random") == 0)
        random_mode((unsigned)atoi(argv[2]), atoi(argv[3]));
    else {
        fprintf(stderr, "usage: %s exhaustive FILE | random SEED SEQUENCES\n", argv[0]);
        return 2;
    }
    return 0;
}
