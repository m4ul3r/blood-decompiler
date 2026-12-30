// A traversal unrolled by one level. Depth bounds the shared and cyclic cases.
#include <stdint.h>

typedef struct node {
    uint32_t key, visits;
    struct node *left, *right;
} Node;

__attribute__((noinline)) static uint32_t note(Node *p, uint32_t trace) {
    return trace * 31 + p->key + ++p->visits;
}

__attribute__((noinline)) static uint32_t walk(Node *p, int depth, uint32_t trace) {
    if (!p) return trace;
    if (depth > 0) {
        Node *r = p->right;
        if (r) {
            if (depth > 1) {
                trace = walk(r->right, depth - 2, trace);
                trace = walk(r->left, depth - 2, trace);
            }
            trace = note(r, trace);
        }
        Node *l = p->left;
        if (l) {
            if (depth > 1) {
                trace = walk(l->right, depth - 2, trace);
                trace = walk(l->left, depth - 2, trace);
            }
            trace = note(l, trace);
        }
    }
    return note(p, trace);
}

//@ i32 recursive_views i32 i32
int recursive_views(int shape, int seed) {
    Node leaf = {7, 0, 0, 0}, child = {11, 0, &leaf, 0}, root = {13, 0, &leaf, &child};
    if (shape & 1) child.right = &root;
    if (shape & 2) root.left = &child;
    Node *first = shape & 4 ? &root : shape & 8 ? &leaf : 0;
    uint32_t trace = walk(first, seed & 7, (uint32_t)seed);
    return trace ^ (root.visits * 3 + child.visits * 5 + leaf.visits * 7);
}
