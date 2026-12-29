// A zero link selects the matched value, not the first value of the table.
#define KEEP __attribute__((noinline))
struct catalogue { int count, key[8], link[8], value[8]; };

KEEP int follow_key(const struct catalogue *c, int wanted) {
    int i, count = c->count;
    if (count <= 0) return 0;
    do {
        i = 0;
        while (c->key[i] != wanted) {
            if (++i == count) return 0;
        }
        wanted = c->link[i];
    } while (wanted);
    return c->value[i];
}

// A direct entry to the match and a separate value carried on a restart.
KEEP int follow_from(const struct catalogue *c, int wanted, int direct) {
    int i, previous = 0;
    if (c->count <= 0) return 0;
    if (direct >= 0 && direct < c->count) {
        i = direct;
        goto found;
    }
    for (;;) {
        for (i = 0; i < c->count; ++i) if (c->key[i] == wanted) break;
        if (i == c->count) return 0;
    found:
        wanted = c->link[i];
        if (!wanted) return c->value[i] ^ previous;
        previous = i + 1;
    }
}

// Random round trips build only acyclic inputs. Links may skip several
// slots; a restart that keeps its old position can miss the next key.
//@ i32 replay_key u32 i32 i32
KEEP int replay_key(unsigned seed, int start, int direct) {
    struct catalogue c;
    c.count = (int)(seed % 9);
    for (int i = 0; i < c.count; ++i) {
        seed = seed * 1664525u + 1013904223u;
        c.key[i] = i + 1;
        c.link[i] = (seed >> 8) % (i + 1u);
        c.value[i] = (int)seed;
    }
    int key = start & 15;
    return follow_key(&c, key) ^ follow_from(&c, key, direct & 15);
}
