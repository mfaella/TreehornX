#include <stdlib.h>
#include <stdbool.h>

/*
 * Iterative red-black tree deletion, NO sentinel: `root` is the top node of
 * the tree, and the final value of the variable `root` is the top node of the
 * resulting tree.
 *
 * The node z holding `key` is found by an ordinary BST descent.  When z has
 * two children, the key of its successor y (the minimum of the right subtree)
 * is copied into z and y is removed instead; otherwise y = z.  y has at most
 * one child x, which takes the place of y, and y is freed.  When y was black,
 * the fix-up pushes the extra black of x up the tree (CLRS cases 1-4, with
 * x possibly NULL: its parent is kept in xp).
 *
 * Preconditions:
 *   - the tree is a valid red-black tree (in particular root is black),
 *   - nothing is assumed about the `parent` fields: the descents assign
 *     q->parent for every node q they visit below root, the rotations assign
 *     the parent fields of the nodes they move, and the fix-up only reads
 *     parent fields of nodes on the path from root to y.  The parent field of
 *     the (old or new) top node is never read.
 *
 * `key` is left uninitialised on purpose: in the verifier's semantics an
 * uninitialised data variable is a non-deterministic input.  An absent key
 * leaves the tree unchanged.
 *
 * red == true : red node,  red == false : black node  (NULL = black)
 */
struct node {
    int data;
    bool red;
    struct node *left;
    struct node *right;
    struct node *parent;
};

void rb_delete(struct node *root) {
    struct node *z;
    struct node *y;
    struct node *x;
    struct node *xp;
    struct node *w;
    struct node *wl;
    struct node *wr;
    struct node *t;
    int key;
    int k;
    bool c;
    bool lc;
    bool rc;

    /* ---- descent: find the node z holding key, parent set on the way down ---- */
    z = root;
    while (z != NULL) {
        k = z->data;
        if (key == k)
            break;
        xp = z;
        if (key < k)
            z = xp->left;
        else
            z = xp->right;
        if (z != NULL)
            z->parent = xp;         /* visited child: assign its parent */
    }
    if (z == NULL)
        return;                     /* key absent (or empty tree) */

    /* ---- y: the node to remove, z itself or its successor ---- */
    y = z;
    t = z->left;
    if (t != NULL) {
        t = z->right;
        if (t != NULL) {
            /* two children: y is the minimum of the right subtree */
            t->parent = z;
            y = t;
            t = y->left;
            while (t != NULL) {
                t->parent = y;
                y = t;
                t = y->left;
            }
            k = y->data;
            z->data = k;            /* the successor's key moves into z */
        }
    }

    /* ---- splice y out: its only child x (maybe NULL) takes its place ---- */
    x = y->left;
    if (x == NULL)
        x = y->right;
    if (y == root) {
        /* y is the top: x becomes the (black) top */
        root = x;
        free(y);
        if (x != NULL)
            x->red = false;
        return;
    }
    xp = y->parent;
    t = xp->left;
    if (t == y)
        xp->left = x;
    else
        xp->right = x;
    if (x != NULL)
        x->parent = xp;
    c = y->red;
    free(y);
    if (c)
        return;                     /* a red node was removed: done */

    /* ---- fix-up: x carries an extra black ---- */
    while (x != root) {
        if (x != NULL) {
            c = x->red;
            if (c)
                break;              /* red x: made black below */
        }
        t = xp->left;
        if (x == t) {
            /* ======== x is a left child; sibling is xp->right ======== */
            w = xp->right;
            c = w->red;
            if (c) {
                /* case 1: red sibling -> recolour and rotate left at xp */
                w->red = false;
                xp->red = true;
                t = w->left;
                xp->right = t;
                if (t != NULL)
                    t->parent = xp;
                if (xp == root) {
                    root = w;       /* w is the new top of the tree */
                } else {
                    z = xp->parent;
                    w->parent = z;
                    t = z->left;
                    if (t == xp)
                        z->left = w;
                    else
                        z->right = w;
                }
                w->left = xp;
                xp->parent = w;
                w = xp->right;
                wl = w->left;
                wr = w->right;
                lc = false;
                if (wl != NULL)
                    lc = wl->red;
                rc = false;
                if (wr != NULL)
                    rc = wr->red;
                if (!lc && !rc) {
                    /* case 2 after case 1: xp is red and absorbs the extra black */
                    w->red = true;
                    xp->red = false;
                    break;
                }
            } else {
                wl = w->left;
                wr = w->right;
                lc = false;
                if (wl != NULL)
                    lc = wl->red;
                rc = false;
                if (wr != NULL)
                    rc = wr->red;
                if (!lc && !rc) {
                    /* case 2: black sibling with black children -> recolour, continue from xp */
                    w->red = true;
                    x = xp;
                    xp = x->parent;
                    continue;
                }
            }
            if (!rc) {
                /* case 3: red left nephew -> recolour and rotate right at w */
                wl->red = false;
                w->red = true;
                t = wl->right;
                w->left = t;
                if (t != NULL)
                    t->parent = w;
                xp->right = wl;
                wl->parent = xp;
                wl->right = w;
                w->parent = wl;
                wr = w;
                w = wl;
            }
            /* case 4: red right nephew -> recolour and rotate left at xp */
            c = xp->red;
            w->red = c;
            xp->red = false;
            wr->red = false;
            t = w->left;
            xp->right = t;
            if (t != NULL)
                t->parent = xp;
            if (xp == root) {
                root = w;       /* w is the new top of the tree */
            } else {
                z = xp->parent;
                w->parent = z;
                t = z->left;
                if (t == xp)
                    z->left = w;
                else
                    z->right = w;
            }
            w->left = xp;
            xp->parent = w;
            break;              /* the extra black is absorbed: done */
        } else {
            /* ======== x is a right child; sibling is xp->left ======== */
            w = xp->left;
            c = w->red;
            if (c) {
                /* case 1: red sibling -> recolour and rotate right at xp */
                w->red = false;
                xp->red = true;
                t = w->right;
                xp->left = t;
                if (t != NULL)
                    t->parent = xp;
                if (xp == root) {
                    root = w;       /* w is the new top of the tree */
                } else {
                    z = xp->parent;
                    w->parent = z;
                    t = z->left;
                    if (t == xp)
                        z->left = w;
                    else
                        z->right = w;
                }
                w->right = xp;
                xp->parent = w;
                w = xp->left;
                wl = w->left;
                wr = w->right;
                lc = false;
                if (wl != NULL)
                    lc = wl->red;
                rc = false;
                if (wr != NULL)
                    rc = wr->red;
                if (!lc && !rc) {
                    /* case 2 after case 1: xp is red and absorbs the extra black */
                    w->red = true;
                    xp->red = false;
                    break;
                }
            } else {
                wl = w->left;
                wr = w->right;
                lc = false;
                if (wl != NULL)
                    lc = wl->red;
                rc = false;
                if (wr != NULL)
                    rc = wr->red;
                if (!lc && !rc) {
                    /* case 2: black sibling with black children -> recolour, continue from xp */
                    w->red = true;
                    x = xp;
                    xp = x->parent;
                    continue;
                }
            }
            if (!lc) {
                /* case 3: red right nephew -> recolour and rotate left at w */
                wr->red = false;
                w->red = true;
                t = wr->left;
                w->right = t;
                if (t != NULL)
                    t->parent = w;
                xp->left = wr;
                wr->parent = xp;
                wr->left = w;
                w->parent = wr;
                wl = w;
                w = wr;
            }
            /* case 4: red left nephew -> recolour and rotate right at xp */
            c = xp->red;
            w->red = c;
            xp->red = false;
            wl->red = false;
            t = w->right;
            xp->left = t;
            if (t != NULL)
                t->parent = xp;
            if (xp == root) {
                root = w;       /* w is the new top of the tree */
            } else {
                z = xp->parent;
                w->parent = z;
                t = z->left;
                if (t == xp)
                    z->left = w;
                else
                    z->right = w;
            }
            w->right = xp;
            xp->parent = w;
            break;              /* the extra black is absorbed: done */
        }
    }

    /* x (red, or the top) absorbs the extra black */
    if (x != NULL)
        x->red = false;
}
