/* Runs each function of a corpus next to its recompiled version, and compares what they pass on, return
   and leave behind. See thumb_calls.py, which writes `originals`, `copies`, `many` and `gaps`. */
#include <stdarg.h>

typedef int (*function)(int, int, int, int);
extern const function originals[], copies[];
extern const int many;
/* For each tag, the words of its call that nobody sets: a number of 64 bits starts at an even one. */
extern const unsigned short gaps[];

/* The global variables of the corpus. */
extern volatile int sink;
extern int shared[16];
extern void *volatile table[8];
extern void **handlers;
extern int (*volatile hook)(const char *, va_list);
extern int vlog(const char *, va_list);

static const int inputs[][5] = {
    {0, 1, 2, 3, 0}, {5, 6, 7, 8, 0}, {2, 2, 2, 2, 0}, {100, 200, 300, 400, 1}, {7, -3, 12345, -99999, 0}, {8, 4, 0, 6, 0},
};

static int system_call(int number, int a, int b, int c) {
    register int r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c, r7 __asm__("r7") = number;
    __asm__ volatile("svc 0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static void say(int k, const char *what) {
    char line[40], digits[12];
    int n = 0, m = 0;
    do { digits[m++] = '0' + k % 10; k /= 10; } while (k);
    while (m) line[n++] = digits[--m];
    line[n++] = ' ';
    while (*what) line[n++] = *what++;
    line[n++] = '\n';
    system_call(4, 1, (int)line, n);
}

static int seen[256], used;
static void note(int word) { if (used < 256) seen[used++] = word; }

/* What all the function pointers lead to. The first argument says how many words there are. */
static int record(int tag, ...) {
    va_list ap;
    va_start(ap, tag);
    int count = (unsigned)tag >> 24 == 0x5a ? tag & 15 : 1;
    note(tag);
    for (int i = 1; i < count; i++) {
        int word = va_arg(ap, int);
        note(gaps[(tag >> 4) & 0xffff] >> i & 1 ? 0 : word);
    }
    va_end(ap);
    return tag & 0xffff;
}

static void *targets[8];

static void reset(int guard) {
    for (int i = 0; i < 16; i++) shared[i] = i * 1001 + 7;
    shared[3] = guard;
    for (int i = 0; i < 8; i++) { targets[i] = (void *)record; table[i] = (void *)record; }
    handlers = targets;
    hook = vlog;
    sink = 0;
    used = 0;
}

/* What an earlier call left on the stack must not stand in for an argument that is missing. */
static __attribute__((noinline)) void fill_stack(int with) {
    volatile int junk[1024];
    for (int i = 0; i < 1024; i++) junk[i] = with + i;
}

/* The functions keep their variables in different places. */
static int is_stack(int value) { int here; return (unsigned)value - ((unsigned)&here - 0x10000) < 0x20000; }

static const char *compare(int k, const int *in) {
    static int words[256], memory[16];
    reset(in[4]);
    fill_stack(0x11110000);
    int result = originals[k](in[0], in[1], in[2], in[3]), count = used, left = sink;
    for (int i = 0; i < used; i++) words[i] = seen[i];
    for (int i = 0; i < 16; i++) memory[i] = shared[i];
    reset(in[4]);
    fill_stack(0x77770000);
    int other = copies[k](in[0], in[1], in[2], in[3]);
    if (used != count) return "calls";
    for (int i = 0; i < used; i++) if (words[i] != seen[i]) return "arguments";
    for (int i = 0; i < 16; i++) if (memory[i] != shared[i]) return "memory";
    if (sink != left && !(is_stack(sink) && is_stack(left))) return "sink";
    return result == other ? "same" : "result";
}

/* The first argument is the function to start with: after a crash, the rest still has to run. */
void run(int *stack) {
    int from = 0;
    if (stack[0] > 1) for (const char *p = (const char *)stack[2]; *p; p++) from = from * 10 + *p - '0';
    for (int k = from; k < many; k++) {
        if (!copies[k]) continue;
        say(k, "runs");
        const char *what = "same";
        for (unsigned i = 0; i < sizeof inputs / sizeof *inputs && what[0] == 's' && what[1] == 'a'; i++) what = compare(k, inputs[i]);
        say(k, what);
    }
    system_call(1, 0, 0, 0);
}

__asm__(".syntax unified\n.thumb\n.global begin\n.thumb_func\nbegin:\n    mov r0, sp\n    bl run\n");
