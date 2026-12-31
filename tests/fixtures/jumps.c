// Jump tables whose bound is not a comparison right before the jump, for tools/roundtrip.py:
// see roundtrip.c for what the `//@` lines mean.
#include <stdint.h>

typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
typedef int32_t i32; typedef int64_t i64;
#define KEEP __attribute__((noinline))
#define RARE __attribute__((noinline, noreturn, cold))

// GCC compares a field in memory, stores to the one next to it, and then loads the first once more for the jump.
struct collector { u8 unused[5]; u8 state; u8 other; u8 busy; i32 work; };
static KEEP i32 one_step(struct collector *c, i32 a) {
    i32 work;
    c->busy = 1;
    switch (c->state) {
    case 0: work = a * 3; break;
    case 1: work = a ^ 77; c->state = 2; break;
    case 2: work = a - 9; break;
    case 3: work = c->work | 5; break;
    case 4: work = a & 1000; c->state = 0; break;
    case 5: work = ~a; break;
    case 6: work = a / 7; break;
    case 7: work = c->work + a; c->state = 8; break;
    case 8: work = 4; break;
    default: return 0;
    }
    c->busy = 0;
    return work;
}
//@ i32 field_between u8* i32
KEEP i32 field_between(u8 *raw, i32 a) {
    struct collector *c = (struct collector *)raw;
    c->state &= 15;
    c->work = a * 5;
    return one_step(c, a) + one_step(c, a + 1) * 3 + c->state;
}

// Each instruction ends with its own copy of the jump to the next one. The table has an entry for every
// value that the mask leaves.
//@ i32 threaded u8* n
KEEP i32 threaded(const u8 *code, int n) {
    static const void *const next[8] = { &&push, &&add, &&times, &&minus, &&skip, &&flip, &&twice, &&done };
    i32 stack[16], top = 0, pc = 0;
    stack[0] = 1;
    if (n <= 0) return 0;
    u8 op = code[pc++];
    goto *next[op & 7];
push: if (top < 15) stack[++top] = op >> 3; if (pc >= n) goto done; op = code[pc++]; goto *next[op & 7];
add: if (top) { stack[top - 1] += stack[top]; top--; } if (pc >= n) goto done; op = code[pc++]; goto *next[op & 7];
times: if (top) { stack[top - 1] *= stack[top]; top--; } if (pc >= n) goto done; op = code[pc++]; goto *next[op & 7];
minus: stack[top] = -stack[top]; if (pc >= n) goto done; op = code[pc++]; goto *next[op & 7];
skip: if (stack[top] & 1) pc += op >> 6; if (pc >= n) goto done; op = code[pc++]; goto *next[op & 7];
flip: stack[top] ^= op; if (pc >= n) goto done; op = code[pc++]; goto *next[op & 7];
twice: if (top < 15) { stack[top + 1] = stack[top]; top++; } if (pc >= n) goto done; op = code[pc++]; goto *next[op & 7];
done: return stack[top] * 31 + top - pc;
}

// No comparison at all: the compiler was told that no other value occurs. The table starts at the lowest case.
static KEEP i32 kind_of(u8 tag, i32 a) {
    switch (tag) {
    case 5: return a + 28;
    case 6: case 38: return a + 8;
    case 7: return a + 16;
    case 8: return a + 40;
    case 10: return a + 80;
    case 9: return a * 3;
    default: __builtin_unreachable();
    }
}
//@ i32 unchecked_cases i32 i32
KEEP i32 unchecked_cases(i32 k, i32 a) { return kind_of((u8)(5 + (u32)k % 6), a) - kind_of(38, a); }

// The index is what a shift leaves of a checked number, or all that it leaves of a word.
//@ i32 shifted_index u32 i32
KEEP i32 shifted_index(u32 k, i32 a) {
    if (k > 15) return a;
    switch (k >> 1) {
    case 0: return a * 3;
    case 1: return a ^ 77;
    case 2: return a - 9;
    case 3: return a | 5;
    case 4: return a & 1000;
    case 5: return ~a;
    case 6: return a / 7;
    default: return 11;
    }
}
//@ i32 top_bits u32 i32
KEEP i32 top_bits(u32 word, i32 a) {
    switch (word >> 29) {
    case 0: return a * 3;
    case 1: return a ^ 77;
    case 2: return a - 9;
    case 3: return a | 5;
    case 4: return a & 1000;
    case 5: return ~a;
    case 6: return a / 7;
    default: return (i32)word;
    }
}

// Some cases only end the program, and GCC moves that call out of the function.
static volatile i32 failures;
static RARE void give_up(void) { failures++; for (;;) __builtin_trap(); }
//@ i32 cases_that_leave i32 i32
KEEP i32 cases_that_leave(i32 k, i32 a) {
    switch ((k & 3) * 3) {
    case 0: return a * 3;
    case 1: give_up();
    case 2: give_up();
    case 3: return a ^ 77;
    case 4: give_up();
    case 5: give_up();
    case 6: return a - 9;
    case 7: give_up();
    case 8: give_up();
    case 9: return a | 5;
    case 10: give_up();
    case 11: return a & 1000;
    case 12: return ~a;
    default: give_up();
    }
}

// Dense and sparse cases, a `char` for the index, a lowest case below zero, cases that run on into the next,
// and one `switch` in another.
//@ i32 nested_cases i8 i32 i32
KEEP i32 nested_cases(signed char c, i32 k, i32 a) {
    switch (c) {
    case -3: a += 5; // fallthrough
    case -2: a *= 3; break;
    case -1: return a ^ 77;
    case 0:
        switch (k & 7) {
        case 0: a -= 9; // fallthrough
        case 1: a |= 5; break;
        case 2: return a & 1000;
        case 3: a = ~a; // fallthrough
        case 4: a /= 7; break;
        case 5: return k;
        default: a += k;
        }
        break;
    case 1: a -= k; // fallthrough
    case 2: a ^= k; break;
    case 3: return 3;
    case 90: return a + 90;
    case 100: return a - 100;
    default: return c;
    }
    return a * 2 + 1;
}

// Two jumps through one table. At first, only the ways in from outside are known, and those leave four of the cases.
// At -O1, GCC makes one jump of them, behind two loads.
//@ i32 two_dispatchers i32 u8*
KEEP i32 two_dispatchers(i32 i, const u8 *code) {
    static const void *const next[8] = { &&one, &&ten, &&hundred, &&thousand, &&times, &&minus, &&last, &&done };
    i32 sum = 0, left = 20;
    u32 k = i & 3;
    if (i & 8) goto second;
first: sum += 3; goto *next[k];
second: sum ^= 5; goto *next[k];
one: sum += 1; if (!--left) return sum; k = *code++ & 7; goto first;
ten: sum += 10; if (!--left) return sum; k = *code++ & 7; goto second;
hundred: sum += 100; if (!--left) return sum; k = *code++ & 7; goto first;
thousand: sum += 1000; if (!--left) return sum; k = *code++ & 7; goto second;
times: sum *= 3; if (!--left) return sum; k = *code++ & 7; goto first;
minus: sum -= 7; if (!--left) return sum; k = *code++ & 7; goto second;
last: return sum * 9;
done: return sum;
}

// Clang computes the address of the entry first and ends with `jmp [reg]`, so those of different ways would meet at one
// jump for both.
//@ i32 two_tables i32 u8*
KEEP i32 two_tables(i32 i, const u8 *code) {
    static const void *const first[4] = { &&a0, &&a1, &&a2, &&a3 };
    static const void *const second[4] = { &&b0, &&b1, &&b2, &&b3 };
    i32 sum = 0, left = 20;
    u32 k = i & 3, m;
enter: sum += 3; goto *first[k];
a0: sum += 1; if (!--left) return sum; k = *code++ & 3; goto enter;
a1: sum ^= 100; m = *code++ & 3; goto up;
a2: sum += 1000; m = *code++ & 3; goto down;
a3: return sum * 9;
up: sum++; goto *second[m];
down: sum--; goto *second[m];
b0: if (!--left) return sum; k = *code++ & 3; goto enter;
b1: sum ^= 9; if (!--left) return sum; k = *code++ & 3; goto enter;
b2: sum *= 5; m = *code++ & 3; if (!--left) return sum; goto up;
b3: sum ^= 77; if (!--left) return sum; k = *code++ & 3; goto enter;
}

// Tables of offsets, which are counted from a label, and a jump to one label or an entry.
//@ i32 offset_tables i32 u8*
KEEP i32 offset_tables(i32 i, const u8 *code) {
    static const i32 first[4] = { &&a0 - &&start, &&a1 - &&start, &&a2 - &&start, &&a3 - &&start };
    static const i32 second[8] = { &&b0 - &&start, &&b1 - &&start, &&b2 - &&start, &&b3 - &&start, &&a1 - &&start, &&a2 - &&start, &&b1 - &&start, &&start - &&start };
    i32 sum = 0, left = 25;
    goto *(&&start + first[i & 3]);
start: if (!--left) return sum - 7; sum += 3; goto *(&&start + second[*code++ & 7]);
a0: sum += 1; goto *(&&start + second[*code++ & 7]);
a1: sum ^= 100; if (!--left) return sum; goto *(sum & 1 ? &&start + first[*code++ & 3] : &&b2);
a2: sum += 1000; if (!--left) return sum; goto *(&&start + first[*code++ & 3]);
a3: return sum * 9;
b0: sum -= 5; if (!--left) return sum; goto *(&&start + first[*code++ & 3]);
b1: sum ^= 9; if (!--left) return sum; goto *(&&start + second[*code++ & 7]);
b2: sum *= 5; if (!--left) return sum; goto *(&&start + first[3 - (*code++ & 3)]);
b3: return sum;
}

// Two paths to the same load of an offset. The byte on each path is masked for that table alone.
//@ i32 masked_tables i32 u8*
KEEP i32 masked_tables(i32 i, const u8 *code) {
    static const i32 small[] = { &&add - &&base, &&done - &&base };
    static const i32 large[] = { &&add - &&base, &&flip - &&base, &&twice - &&base, &&done - &&base };
    const i32 *table;
    u8 index;
    i32 sum = i, left = 12;
    if (i & 1) goto more;
less:
    table = small;
    index = *code++ & 1;
    goto next;
more:
    table = large;
    index = *code++ & 3;
next:
    goto *(&&base + table[index]);
base: return -1;
add: sum += 5; if (--left) goto more; return sum;
flip: sum ^= 7; if (--left) goto less; return sum;
twice: sum *= 2; if (--left) goto less;
done: return sum + 1;
}

// The first jump uses a slice of p. The other can still use all of p, and its mask
// is selected independently of the table.
//@ u32 sliced_tables u32 u32 u32
KEEP u32 sliced_tables(u32 which, u32 wide, u32 x) {
    static const void *const p[] = { &&p0, &&p1, &&p2, &&p3 };
    static const void *const q[] = { &&q0, &&q1, &&q2, &&q3 };
    if (which & 2) goto *p[2 + (x & 1)];
    const void *const *table = (which & 1) ? p : q;
    goto *table[x & ((wide & 1) ? 3 : 1)];
p0: return 10;
p1: return 11;
p2: return 12;
p3: return 13;
q0: return 20;
q1: return 21;
q2: return 22;
q3: return 23;
}

// Each step chooses the next table but uses this step's index with the previous table.
static volatile u32 chosen;
//@ u32 delayed_table u32
KEEP u32 delayed_table(u32 x) {
    static const void *const p[] = { &&p0, &&p1, &&p2, &&p3 };
    static const void *const q[] = { &&q0, &&q1, &&q2, &&q3 };
    const void *const *next = q, *const *now;
    u32 r = 0, i, left = 4;
step:
    if (!left--) return r;
    now = next;
    if (x & 1) { chosen = 1; next = p; i = (x >> 1) & 1; }
    else { chosen = 2; next = q; i = (x >> 1) & 3; }
    x >>= 3;
    goto *now[i];
p0: r = r * 10 + 1; goto step;
p1: r = r * 10 + 2; goto step;
p2: r = r * 10 + 3; goto step;
p3: r = r * 10 + 4; goto step;
q0: r = r * 10 + 5; goto step;
q1: r = r * 10 + 6; goto step;
q2: r = r * 10 + 7; goto step;
q3: r = r * 10 + 8; goto step;
}

// An interpreter with a table for each of its three states. The same number means something else in each.
//@ i32 table_by_state i32 u8*
KEEP i32 table_by_state(i32 state, const u8 *code) {
    static const void *const idle[4] = { &&add, &&wake, &&skip, &&stop };
    static const void *const busy[4] = { &&twice, &&sleep, &&add, &&fail };
    static const void *const asleep[2] = { &&wake, &&skip };
    i32 sum = 1, left = 30;
    if (state & 1) goto run; else goto rest;
rest: if (!--left) return sum; goto *(state & 2 ? asleep[*code++ & 1] : idle[*code++ & 3]);
run: if (!--left) return sum; goto *busy[*code++ & 3];
add: sum += 11; if (state & 1) goto run; goto rest;
skip: code++; sum ^= 6; goto rest;
twice: sum *= 2; goto run;
wake: state = 1; sum -= 4; goto run;
sleep: state = sum & 2; goto rest;
stop: return sum + 1000;
fail: return -sum;
}

// One table for four jumps. The first one takes any entry. The bits of the others only leave some, which start in the middle of it.
static volatile u32 entry;
//@ u32 parts_of_a_table u32 u32 u32
KEEP u32 parts_of_a_table(u32 which, u32 i, u32 x) {
    static const void *const p[] = { &&p0, &&p1, &&p2, &&p3, &&p4, &&p5, &&p6, &&p7 };
    entry = i % 8;
    if ((which & 3) == 0) goto *p[entry];
    if ((which & 3) == 1) goto *p[(i & 1) | 2];
    if ((which & 3) == 2) goto *p[4 + ((i & 3) ^ 1)];
    goto *(p + 8)[(i32)(i | ~3u)];
p0: return x + 10;
p1: return x * 11;
p2: return x ^ 12;
p3: return 13 - x;
p4: return x * 14 + i;
p5: return x * 15 - i;
p6: return (x + 16) ^ i;
p7: return x * 17;
}

// Some rare cases, which GCC moves into a part of its own. The first of them comes after other code there.
static volatile i32 warnings;
static __attribute__((noinline, cold)) void note_rare(i32 k) { warnings += k; }
//@ i32 rare_cases u32 i32
KEEP i32 rare_cases(u32 word, i32 a) {
    i32 r = a * 7;
    switch (word & 7) {
    case 0: r ^= 33; break;
    case 1: note_rare(a); r += 2; break;
    case 2: r = a - 9; break;
    case 3: r = warnings & 0; break;
    case 4: note_rare(r); note_rare(3); r -= a; break;
    case 5: r = ~a; break;
    case 6: r = a / 7; break;
    case 7: note_rare(a + 1); r ^= 9; break;
    }
    return r * 5 + (word >> 3);
}

// A table without a check next to one with a check, in both orders. Clang counts the first kind from five entries before
// its start on i386.
static __attribute__((noinline)) i32 checked_first(u8 tag, u32 k, i32 a) {
    switch (k) {
    case 0: a += 3; break;
    case 1: a *= 5; break;
    case 2: a ^= 9; break;
    case 3: a -= 70; break;
    case 4: a = ~a; break;
    case 5: a &= 0x5555; break;
    case 6: a |= 0x101; break;
    case 7: a /= 3; break;
    default: return 7;
    }
    warnings++;
    switch (tag) {
    case 5: return a * 3;
    case 6: return a ^ 77;
    case 7: warnings += 2; return a - 9;
    case 8: return a >> 2;
    case 9: return a & 1000;
    case 10: return ~a;
    case 11: return a % 11;
    default: __builtin_unreachable();
    }
}
static __attribute__((noinline)) i32 checked_last(u8 tag, u32 k, i32 a) {
    switch (tag) {
    case 5: a += 3; break;
    case 6: a *= 5; break;
    case 7: a ^= 9; break;
    case 8: a -= 70; break;
    case 9: a = ~a; break;
    case 10: a &= 0x5555; break;
    case 11: a |= 0x101; break;
    default: __builtin_unreachable();
    }
    warnings++;
    switch (k) {
    case 0: return a * 3;
    case 1: return a ^ 77;
    case 2: warnings += 2; return a - 9;
    case 3: return a >> 2;
    case 4: return a & 1000;
    case 5: return ~a;
    case 6: return a % 11;
    default: return 5;
    }
}
//@ i32 tables_in_a_row u32 u32 i32
KEEP i32 tables_in_a_row(u32 tag, u32 k, i32 a) { return checked_first(tag % 7 + 5, k % 10, a) ^ checked_last(tag % 7 + 5, k % 9, a); }

// Two tables without a check. The first ends where the second starts, and nothing else shows that.
static __attribute__((noinline)) i32 unchecked_twice(u8 first, u8 second, i32 a) {
    switch (first) {
    case 0: a ^= 77; break;
    case 1: a -= 9; break;
    case 2: a = a * 5 + 1; break;
    case 3: a /= 7; break;
    case 4: a = ~a; break;
    case 5: a &= 1000; break;
    case 6: a |= 257; break;
    case 7: a >>= 2; break;
    default: __builtin_unreachable();
    }
    warnings++;
    switch (second) {
    case 0: a &= 1000; break;
    case 1: a |= 257; break;
    case 2: a /= 7; break;
    case 3: a -= 9; break;
    case 4: a *= 3; break;
    case 5: a += 5; break;
    case 6: a = ~a; break;
    case 7: a = -a; break;
    case 8: a %= 11; break;
    default: __builtin_unreachable();
    }
    warnings++;
    return a;
}
//@ i32 two_without_a_check u32 u32 i32
KEEP i32 two_without_a_check(u32 k, u32 m, i32 a) { return unchecked_twice(k % 8, m % 9, a); }

// The numbers below 0 are above any limit in a comparison without a sign.
//@ i32 below_zero u32 u32 i32
KEEP i32 below_zero(u32 x, u32 y, i32 a) {
    i32 d = (i32)(x & 7) - (i32)(y & 7);
    if ((u32)d < 3) return 1;
    switch (d) {
    case -7: return a * 3;
    case -6: return a ^ 77;
    case -5: return a - 9;
    case -4: return a & 1000;
    case -3: return ~a;
    case -2: return a % 7;
    case -1: return a + 5;
    case 3: return a * 7;
    case 4: return a ^ 99;
    case 5: return a | 9;
    case 6: return a & 10;
    case 7: return -a;
    default: __builtin_unreachable();
    }
}
