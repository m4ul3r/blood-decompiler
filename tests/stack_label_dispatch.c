// Each two-bit instruction dispatches through the private copy. The
// last pair is always a stop, so arbitrary input programs terminate.
//@ u32 stack_label_dispatch u32 u32 u32*
unsigned stack_label_dispatch(unsigned program, unsigned value, unsigned *state) {
    static const void *const labels[] = { &&add, &&subtract, &&scale, &&finish };
    const void *table[4];
    __builtin_memcpy(table, labels, sizeof table);
    __asm__ volatile ("" : : "r"(table) : "memory");
    program |= 3u << 30;
    goto *table[program & 3];
add:
    state[0]++;
    value += 3;
    program >>= 2;
    goto *table[program & 3];
subtract:
    state[1]++;
    value -= 7;
    program >>= 2;
    goto *table[program & 3];
scale:
    state[2]++;
    value *= 5;
    program >>= 2;
    goto *table[program & 3];
finish:
    state[3] = value;
    return value;
}
