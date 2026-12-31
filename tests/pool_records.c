// Equal prefixes do not give allocations of different extents a common type.
#if defined(__GNUC__) && !defined(__clang__)
#define KEEP __attribute__((noipa))
#else
#define KEEP __attribute__((noinline))
#endif
typedef unsigned U;
struct pool { unsigned char *bytes; U used, capacity; };
struct entry { U key, next; };
struct table { U key, next; unsigned short bits; unsigned char padding[254]; U marker; };
struct header { U kind; unsigned short type, count; };
_Static_assert(sizeof(struct entry) == 8 && sizeof(struct table) == 268, "unexpected layout");

KEEP void *reserve_bytes(struct pool *p, U size) {
    if (!p || size > ~3u) return 0;
    U used = p->used, amount = (size + 3) & ~3u;
    if (used > p->capacity || p->capacity - used < amount) return 0;
    p->used = used + amount;
    return p->bytes + used;
}

KEEP void *request_bytes(struct pool *p, U size) {
    if (!size) return 0;
    return reserve_bytes(p, size);
}

KEEP void *copy_bytes(struct pool *p, const unsigned char *src, U count) {
    if (!src) return 0;
    unsigned char *dest = request_bytes(p, count);
    return dest ? __builtin_memcpy(dest, src, count) : 0;
}

KEEP int add_entry(struct pool *p, struct entry **slot, U key) {
    struct entry *e = request_bytes(p, sizeof *e);
    if (!e) return 0;
    e->key = key;
    e->next = *slot ? (*slot)->key : 0;
    *slot = e;
    return 1;
}

KEEP int add_table(struct pool *p, struct table **slot, U key) {
    struct table *t = request_bytes(p, sizeof *t);
    if (!t) return 0;
    t->key = key;
    t->next = *slot ? (*slot)->key : 0;
    t->bits = (unsigned short)(key >> 8);
    t->marker = key ^ 0x9ba56c21;
    *slot = t;
    return 1;
}

KEEP U read_marker(const struct table *t) { return t->marker; }

// A fixed-size constructor returning one kind of object is not a generic
// allocator, even though it uses the same backing store.
KEEP struct header *make_header(struct pool *p, U kind) {
    struct header *h = reserve_bytes(p, sizeof *h);
    if (h) {
        h->kind = kind;
        h->type = (unsigned short)(kind >> 3);
        h->count = (unsigned short)kind;
    }
    return h;
}
KEEP U read_header(const struct header *h) { return h->kind + h->count; }
KEEP U made_header(struct pool *p, U kind) {
    struct header *h = make_header(p, kind);
    return h ? read_header(h) : 0;
}

//@ u32 pool_round u32 u32
KEEP U pool_round(U key, U capacity) {
    U words[144];
    struct pool p = { (unsigned char *)words, 0, capacity % 577 };
    struct entry *a = 0;
    struct table *b = 0;
    U x = add_entry(&p, &a, key) ? a->key : 1;
    U y = add_table(&p, &b, key + 1) ? read_marker(b) : 2;
    U z = made_header(&p, key + 2);
    if (b) {
        struct table *copy = copy_bytes(&p, (const unsigned char *)b, sizeof *b);
        if (copy) z ^= read_marker(copy);
    }
    return x ^ y ^ z ^ p.used;
}

// The temporary position is observable but is not the final cursor.
struct observed { U a; unsigned short b, c; U d, e; };
KEEP struct observed *inspect_position(struct pool *p, U distance, U *observer, U *seen) {
    U old = p->used;
    p->used = old + distance;
    *seen = *observer;
    p->used = old;
    return (struct observed *)(p->bytes + old);
}
KEEP U read_observed(const struct observed *e) { return e->a + e->b + e->c + e->d + e->e; }

//@ u32 observe_pool_round u32 u32
KEEP U observe_pool_round(U key, U distance) {
    struct observed rows[2] = {{key, 4, 5, 6, 7}, {key + 1, 9, 10, 11, 12}};
    struct pool p = { (unsigned char *)rows, key & 1 ? sizeof rows[0] : 0, sizeof rows };
    U independent = key ^ 19, seen = 0;
    U *observer = key & 2 ? &p.used : &independent;
    const struct observed *e = inspect_position(&p, distance, observer, &seen);
    return read_observed(e) ^ seen ^ p.used;
}
