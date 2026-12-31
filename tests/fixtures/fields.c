// A field that holds a number at some times and a pointer at others, as in Lua, SQLite and other interpreters. What is
// known of the pointer says nothing about the number: tools/check_types.py checks that `limit_of` returns a number.
#include <stdlib.h>
#define KEEP __attribute__((noinline))
struct value { union { long long number; void *pointer; } u; int kind; };
KEEP void clear(struct value *v) { if (v->kind == 2) free(v->u.pointer); v->kind = 0; }
KEEP void put_number(struct value *v, long long n) { clear(v); v->u.number = n; v->kind = 1; }
KEEP long long scaled(struct value *v, long long by) { long long n = by * 3; put_number(v, by); return n; }
KEEP long long limit_of(const long long *table) { return table[3]; }
KEEP void store_limit(struct value *v, const long long *table) { put_number(v, limit_of(table)); }
//@ i64 holds_numbers i64* i64
long long holds_numbers(const long long *table, long long by) {
    struct value v = { { 5 }, 0 };
    store_limit(&v, table);
    long long n = scaled(&v, by) + limit_of(table) * 2;
    return n + v.u.number;
}
