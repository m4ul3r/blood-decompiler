// Calls trusted original and rebuilt functions with identical inputs under
// qemu-arm (AAPCS32 hard float), qemu-aarch64, qemu-mips or qemu-mipsel, or on i386, for tools/roundtrip.py.
//
//   arm_runner DESCRIPTION ORIGINAL.so REBUILT.so [NAME KIND]...
//
// The description starts with `struct heading`. For each function follow a `struct function`, the kinds
// of its result and arguments, its name, and the arguments of all trials. Everything is padded to
// 8 bytes. Standard output gets one line for each function:
//
//   NAME CALLS SKIPPED same
//   NAME CALLS SKIPPED differs TRIAL WANTED GOT MEMORY   results in hexadecimal or SIGFPE, MEMORY is 1 if it differs
//   NAME CALLS SKIPPED ended SIGNAL                      the rebuilt version crashed, did not finish, or
//                                                        left the process, which is signal 0
//   NAME 0 0 missing VERSION                             a library lacks the function
//
// After the libraries come functions whose rebuilt version returns a narrower number than the original, and
// what: "s8", "i8", "s16", "i16", "s32" or "i32", see `struct kind`.
//
// SKIPPED counts the trials that had to be left out because the original itself crashed or did not
// finish.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <unistd.h>

enum { REGISTERS = 8, STACK = 16, SLACK = 64, ARENA = 1 << 16 };
// Processor time, because a busy machine must not make a correct function look endless. The limit on real
// time is only for functions that sleep.
enum { SECONDS = 10, REAL_SECONDS = 600 };

struct heading { uint32_t functions, trials; };
// Scalar classes: 'v' void, 'i' unsigned, 's' signed, 'f' floating point.
// 't' is a returned string and 'b' a buffer with a size in bytes.
struct kind { char class; uint8_t bits; uint16_t size; };
// `size` counts the bytes of everything about the function, this structure included.
struct function { uint32_t size; uint16_t arguments, name_size; struct kind kinds[]; };

// What one call finds in the registers for arguments and on the stack.
struct registers { uint64_t whole[REGISTERS]; double real[REGISTERS]; uint64_t stack[STACK]; };

// Supply every argument register and enough stack slots for the packed call.
#define EIGHT(type) type, type, type, type, type, type, type, type
#define EIGHT_OF(v, at) v[at], v[at + 1], v[at + 2], v[at + 3], v[at + 4], v[at + 5], v[at + 6], v[at + 7]
#ifdef __arm__
#ifndef __ARM_PCS_VFP
#error The ARM32 runner requires the hard-float ABI
#endif
// R0..R3 occupy two doublewords. D0..D7 also cover all sixteen single lanes.
#define CORE_TYPES uint64_t, uint64_t
#define CORE_VALUES(v) v[0], v[1]
#elif !defined __i386__
#define CORE_TYPES EIGHT(uint64_t)
#define CORE_VALUES(v) EIGHT_OF(v, 0)
#endif
#ifdef __i386__
// cdecl has everything on the stack, in words of four bytes.
#define PARAMETERS EIGHT(uint64_t), EIGHT(uint64_t)
#else
#define PARAMETERS CORE_TYPES, EIGHT(double), EIGHT(uint64_t), EIGHT(uint64_t)
#endif
#ifdef __i386__
#define PASS(r) EIGHT_OF(r->stack, 0), EIGHT_OF(r->stack, 8)
#else
#define PASS(r) CORE_VALUES(r->whole), EIGHT_OF(r->real, 0), EIGHT_OF(r->stack, 0), EIGHT_OF(r->stack, 8)
#endif

// The child process tells its parent here what it was doing when it ended.
enum version { NEITHER, ORIGINAL, REBUILT, DONE };
struct progress { uint32_t trial, version, skipped; uint64_t calls; };
static volatile struct progress *progress;
static FILE *report;

// Both versions find their buffers at the same addresses, so a result that depends on those is the same.
static uint8_t fresh[ARENA], arena[ARENA] __attribute__((aligned(64))), wanted_memory[ARENA];

static void fail(const char *problem) {
    fprintf(stderr, "%s\n", problem);
    exit(2);
}

static size_t padded(size_t size) { return (size + 7) & ~(size_t)7; }

static size_t argument_size(struct kind kind) { return kind.class == 'b' ? padded(kind.size) : 8; }

static const uint8_t *read_description(const char *path, size_t *size) {
    struct stat info;
    int file = open(path, O_RDONLY);
    if (file < 0 || fstat(file, &info) != 0) fail("cannot open the description");
    const uint8_t *data = mmap(0, info.st_size, PROT_READ, MAP_PRIVATE, file, 0);
    if (data == MAP_FAILED) fail("cannot read the description");
    close(file);
    *size = info.st_size;
    return data;
}

static uint64_t next_random(uint64_t *state) {
    uint64_t v = *state += 0x9e3779b97f4a7c15;
    v = (v ^ v >> 30) * 0xbf58476d1ce4e5b9;
    v = (v ^ v >> 27) * 0x94d049bb133111eb;
    return v ^ v >> 31;
}

static const char *function_name(const struct function *f) { return (const char *)&f->kinds[f->arguments + 1]; }

static const uint8_t *first_trial(const struct function *f) {
    return (const uint8_t *)f + padded(sizeof *f + (f->arguments + 1) * sizeof(struct kind) + f->name_size);
}

static size_t trial_size(const struct function *f) {
    size_t size = 0;
    for (int i = 1; i <= f->arguments; i++) size += argument_size(f->kinds[i]);
    return size;
}

// Compute the destinations once per function; `place_arguments` fills them
// with a fresh trial in the child. Offsets and widths are in bytes.
static struct slot { size_t offset, width; } slots[4 + 16 + 2 * STACK];

#ifdef __mips__
#include "mips_runner.h"
#else
#define CALL_AS(T) ((T (*)(PARAMETERS))function)(PASS(r))
#endif

#ifdef __arm__
static struct slot arm32_slot(struct kind kind, size_t *core, unsigned *lanes, size_t *stack) {
    size_t width = kind.bits == 64 ? 8 : 4;
    if (kind.class == 'f') {
        // A later single may backfill the hole before an aligned double,
        // but no VFP argument returns to registers after the first spill.
        unsigned count = width / 4;
        for (unsigned i = 0; i + count <= 16; i += count) {
            unsigned mask = ((1u << count) - 1) << i;
            if (*lanes & mask) continue;
            *lanes |= mask;
            return (struct slot){offsetof(struct registers, real) + 4 * i, width};
        }
        *lanes = 0xffff;
    } else {
        if (width == 8) *core = padded(*core);
        if (*core + width <= 16) {
            *core += width;
            return (struct slot){offsetof(struct registers, whole) + *core - width, width};
        }
        *core = 16;
    }
    if (width == 8) *stack = padded(*stack);
    *stack += width;
    return (struct slot){offsetof(struct registers, stack) + *stack - width, width};
}
#endif

// Rejects what would make the runner itself read or write in the wrong place.
static void check_function(const struct function *f, uint32_t trials) {
    if (f->size != (size_t)(first_trial(f) - (const uint8_t *)f) + trials * trial_size(f)) fail("the description is damaged");
    if (f->arguments > sizeof slots / sizeof *slots) fail("too many function arguments");
    size_t whole = 0, on_stack = 0, memory = 0;
    unsigned real = 0;
    for (int i = 0; i < f->arguments; i++) {
        struct kind kind = f->kinds[i + 1];
        if (kind.class == 'b') memory += padded(kind.size) + 2 * SLACK;
#ifdef __arm__
        slots[i] = arm32_slot(kind, &whole, &real, &on_stack);
#elif defined __mips__
        (void)real;
        slots[i] = mips_slot(kind, &whole, &on_stack);
#elif defined __i386__
        (void)whole, (void)real;
        size_t width = kind.bits == 64 ? 8 : 4;
        slots[i] = (struct slot){offsetof(struct registers, stack) + on_stack, width};
        on_stack += width;
#else
        size_t offset;
        if (kind.class == 'f' && real < REGISTERS) offset = offsetof(struct registers, real) + 8 * real++;
        else if (kind.class != 'f' && whole < REGISTERS) offset = offsetof(struct registers, whole) + 8 * whole++;
        else { offset = offsetof(struct registers, stack) + on_stack; on_stack += 8; }
        slots[i] = (struct slot){offset, 8};
#endif
    }
    if (on_stack > STACK * 8) fail("a function has more arguments than STACK allows");
    if (memory > ARENA) fail("the buffers of a function do not fit into ARENA");
}

// Puts the arguments of one trial where the calling convention wants them, and the contents of buffers
// into `fresh`. Returns how much of that is in use. Unused registers and the bits above a narrow argument
// are random: the caller of a function on ARM64 does not extend anything.
static size_t place_arguments(const struct function *f, const uint8_t *values, uint32_t trial, struct registers *to) {
    uint64_t state = trial;
    size_t memory = 0;
    for (int i = 0; i < REGISTERS; i++) {
        to->whole[i] = next_random(&state);
        uint64_t bits = next_random(&state);
        memcpy(&to->real[i], &bits, sizeof bits);
    }
    for (int i = 0; i < STACK; i++) to->stack[i] = next_random(&state);
    for (int i = 1; i <= f->arguments; i++) {
        struct kind kind = f->kinds[i];
        uint64_t value;
        if (kind.class == 'b') {
            memset(fresh + memory, 0x5a, SLACK);
            memcpy(fresh + memory + SLACK, values, kind.size);
            memset(fresh + memory + SLACK + kind.size, 0xa5, padded(kind.size) - kind.size + SLACK);
            value = (uintptr_t)(arena + memory + SLACK);
            memory += padded(kind.size) + 2 * SLACK;
        } else {
            memcpy(&value, values, 8);
#if defined __arm__ || defined __i386__ || defined __mips__
            // Extend narrow integral arguments to a full word.
            if (kind.class == 's' && kind.bits < 32 && (value & (1u << (kind.bits - 1))))
                value |= UINT32_MAX << kind.bits;
#else
            if (kind.bits < 64) value |= next_random(&state) << kind.bits;
#endif
        }
        values += argument_size(kind);
        struct slot dest = slots[i - 1];
        if (dest.width == 4) {
            uint32_t word = value;
            memcpy((uint8_t *)to + dest.offset, &word, sizeof word);
        } else memcpy((uint8_t *)to + dest.offset, &value, sizeof value);
    }
    return memory;
}

// Calls one version. A string that the result points to is copied right here, so that a wrong pointer
// counts as a crash of this version, and `text` stays empty for other results.
static uint64_t call(void *function, const struct function *f, const struct registers *r, size_t memory, char **text, int *trapped) {
    struct kind result = f->kinds[0];
    uint64_t value;
    memcpy(arena, fresh, memory);
    progress->calls++;
    *text = 0;
    *trapped = 0;
#ifdef __mips__
    if (sigsetjmp(overflow, 1)) { *trapped = 1; return 0; }
    union core_words a;
    memcpy(&a, r->whole, sizeof a);
    unsigned first = leading_float(f, 1), second = leading_float(f, 2);
#endif
    if (result.class == 'f' && result.bits == 32) {
        float real = CALL_AS(float);
        // Which "not a number" it is depends on the order of operands, which C leaves open.
        if (real != real) real = __builtin_nanf("");
        uint32_t bits;
        memcpy(&bits, &real, sizeof bits);
        value = bits;
    } else if (result.class == 'f') {
        double real = CALL_AS(double);
        if (real != real) real = __builtin_nan("");
        memcpy(&value, &real, 8);
#ifdef __mips__
    } else if (result.bits < 64 || result.class == 't') {
        // On big-endian O32, v0 is the high word of a pair, but the only word of a narrow result.
        value = CALL_AS(uint32_t);
#endif
    } else value = CALL_AS(uint64_t);
    if (result.class == 'v') return 0;
    if (result.class == 't') {
        value = (uintptr_t)value;
        if (value && !(*text = strdup((const char *)(uintptr_t)value))) fail("no memory for a string");
        return value != 0;
    }
    return result.bits < 64 ? value & ((1ull << result.bits) - 1) : value;
}

// What a caller in C makes of the `result` of a function that is `shown` with something narrower.
static uint64_t extended(uint64_t value, struct kind result, struct kind shown) {
    uint64_t sign = shown.class == 's' ? 1ull << (shown.bits - 1) : 0;
    value = ((value & ((1ull << shown.bits) - 1)) ^ sign) - sign;
    return result.bits < 64 ? value & ((1ull << result.bits) - 1) : value;
}

static void begin_line(const struct function *f, const char *outcome) {
    fprintf(report, "%s %llu %u %s", function_name(f), (unsigned long long)progress->calls, progress->skipped, outcome);
}

static void print_result(uint64_t value, const char *text, int trapped) {
    if (trapped) { fputs(" SIGFPE", report); return; }
    if (!text) { fprintf(report, " %llx", (unsigned long long)value); return; }
    fputs(" \"", report);
    for (; *text; text++) fprintf(report, "%02x", (uint8_t)*text);
}

// Runs in a process of its own, because a wrong function may crash, never end, or damage memory.
static void compare(const struct function *f, struct kind shown, void *original, void *rebuilt, uint32_t trials, const uint8_t *skip) {
    struct registers registers;
    const uint8_t *values = first_trial(f);
#ifdef __mips__
    if (signal(SIGFPE, on_overflow) == SIG_ERR) fail("cannot catch MIPS overflow");
#endif
    for (uint32_t k = 0; k < trials; k++, values += trial_size(f)) {
        if (skip[k]) continue;
        size_t memory = place_arguments(f, values, k, &registers);
        char *wanted_text, *text;
        int wanted_trap, trap;
        progress->trial = k;
        progress->version = ORIGINAL;
        uint64_t wanted = call(original, f, &registers, memory, &wanted_text, &wanted_trap);
        memcpy(wanted_memory, arena, memory);
        progress->version = REBUILT;
        uint64_t got = call(rebuilt, f, &registers, memory, &text, &trap);
        // Compilers keep the upper half of a register for an `int` clear, so it may only be right by chance, and
        // the number only if nobody looks there. Both have to be right. Above 8 or 16 bits can be anything.
        if (shown.bits && !trap && (got == wanted || shown.bits < 32)) got = extended(got, f->kinds[0], shown);
        int other_memory = memcmp(wanted_memory, arena, memory) != 0;
        if (wanted_trap != trap || wanted != got || other_memory || (text && strcmp(wanted_text, text) != 0)) {
            begin_line(f, "differs");
            fprintf(report, " %u", k);
            print_result(wanted, wanted_text, wanted_trap);
            print_result(got, text, trap);
            fprintf(report, " %d\n", other_memory);
            return;
        }
        free(wanted_text);
        free(text);
    }
    begin_line(f, "same\n");
}

static void limit_time(void) {
    struct itimerval limit = { .it_value = { .tv_sec = SECONDS } };
    setitimer(ITIMER_PROF, &limit, 0);
    alarm(REAL_SECONDS);
}

// Each process starts from the libraries as they were loaded. If the original crashes, all trials run
// again without that one: the compiler broke it for these arguments, so there is nothing to compare.
static void check(const struct function *f, struct kind shown, void *original, void *rebuilt, uint32_t trials, uint8_t *skip) {
    memset(skip, 0, trials);
    progress->calls = progress->skipped = 0;
    for (;;) {
        int status;
        progress->version = NEITHER;
        pid_t child = fork();
        if (child < 0) fail("cannot start a process");
        if (child == 0) {
            // Incomplete functions crash on purpose, so the system need not write that down.
            prctl(PR_SET_DUMPABLE, 0);
            limit_time();
            compare(f, shown, original, rebuilt, trials, skip);
            fflush(report);
            progress->version = DONE;
            _exit(0);
        }
        if (waitpid(child, &status, 0) != child) fail("lost a process");
        if (progress->version == DONE) return;
        if (progress->version != ORIGINAL) {
            begin_line(f, "ended");
            fprintf(report, " %d\n", WIFSIGNALED(status) ? WTERMSIG(status) : 0);
            return;
        }
        skip[progress->trial] = 1;
        progress->skipped++;
    }
}

static void *load(const char *path, const char *version) {
    // As in Native.load, a fragment's own dependencies precede the runner's libc.
    void *library = dlopen(path, RTLD_NOW | RTLD_LOCAL | RTLD_DEEPBIND);
    if (library) return library;
    fprintf(stderr, "the %s library does not load: %s\n", version, dlerror());
    exit(2);
}

// Looks only in the library itself. `dlsym` also finds what the C library has under that name.
static void *find(void *library, const char *path, const char *name) {
    Dl_info info;
    void *found = dlsym(library, name);
    return found && dladdr(found, &info) && strcmp(info.dli_fname, path) == 0 ? found : 0;
}

// What the rebuilt version of a function returns, if the command line says that this is narrower.
static struct kind shown_kind(const char *name, char **words) {
    for (; words[0] && words[1]; words += 2)
        if (strcmp(name, words[0]) == 0) return (struct kind){ .class = words[1][0], .bits = atoi(words[1] + 1) };
    return (struct kind){0};
}

int main(int count, char **words) {
    if (count < 4 || count % 2) fail("usage: arm_runner DESCRIPTION ORIGINAL REBUILT [NAME KIND]...");
    // Functions may print. That must not end up between the results.
    report = fdopen(dup(1), "w");
    if (!report || !freopen("/dev/null", "w", stdout)) fail("cannot set up the output");
    struct rlimit none = { 0, 0 };
    setrlimit(RLIMIT_CORE, &none);
    progress = mmap(0, sizeof *progress, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (progress == MAP_FAILED) fail("no shared memory");

    size_t size;
    const uint8_t *data = read_description(words[1], &size);
    const struct heading *heading = (const struct heading *)data;
    void *original = load(words[2], "original"), *rebuilt = load(words[3], "rebuilt");
    uint8_t *skip = malloc(heading->trials + 1);
    if (!skip) fail("no memory");
    size_t at = sizeof *heading;
    for (uint32_t i = 0; i < heading->functions; i++) {
        const struct function *f = (const struct function *)(data + at);
        if (at + sizeof *f > size || at + f->size > size) fail("the description ends too early");
        check_function(f, heading->trials);
        void *theirs = find(original, words[2], function_name(f)), *ours = find(rebuilt, words[3], function_name(f));
        if (theirs && ours) check(f, shown_kind(function_name(f), words + 4), theirs, ours, heading->trials, skip);
        else fprintf(report, "%s 0 0 missing %s\n", function_name(f), theirs ? "rebuilt" : "original");
        fflush(report);
        at += f->size;
    }
    return 0;
}
