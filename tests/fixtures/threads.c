// A program whose threads and signal handler watch each other's memory. It only ends, and only prints the
// same, if a rebuilt one uses memory as often and in the same order:
//
//     gcc -O2 -pthread -o /tmp/threads tests/fixtures/threads.c
//     tools/rebuild.py /tmp/bloodcomp /tmp/threads -o /tmp/rebuilt --run 'PATH=$PATH:/tmp; threads'
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <unistd.h>
#define KEEP __attribute__((noinline))
#if defined __aarch64__ || defined __arm__
#define PAUSE() __asm__ volatile("yield")
#else
#define PAUSE() __builtin_ia32_pause()
#endif
struct seq { atomic_uint version; atomic_long a, b; };
static struct seq shared;
static atomic_int ready, stop, phase;
static volatile sig_atomic_t alarmed;
static volatile long progress = -1;
static unsigned long checked, bad;
static int moved;
enum { STEPS = 8 };

KEEP void wait_for(atomic_int *p, int v) { while (atomic_load_explicit(p, memory_order_acquire) != v) PAUSE(); }
// A reader can race with a writer even on a sample it later discards. The data accesses must
// be atomic too; the version and fences still have to keep the two values together.
KEEP long read_pair(struct seq *s) {
    unsigned v;
    long a, b;
    do {
        v = atomic_load_explicit(&s->version, memory_order_acquire);
        a = atomic_load_explicit(&s->a, memory_order_relaxed);
        b = atomic_load_explicit(&s->b, memory_order_relaxed);
        atomic_thread_fence(memory_order_acquire);
    } while ((v & 1) || atomic_load_explicit(&s->version, memory_order_relaxed) != v);
    return b - a;
}
KEEP void write_pair(struct seq *s, long k) {
    unsigned v = atomic_load_explicit(&s->version, memory_order_relaxed);
    atomic_store_explicit(&s->version, v + 1, memory_order_relaxed);
    atomic_thread_fence(memory_order_release);
    atomic_store_explicit(&s->a, k, memory_order_relaxed);
    atomic_store_explicit(&s->b, k + 7, memory_order_relaxed);
    atomic_store_explicit(&s->version, v + 2, memory_order_release);
}
static void *reader(void *arg) {
    do {
        if (read_pair(&shared) != 7) bad++;
        if (++checked == 1) atomic_store_explicit(&ready, 1, memory_order_release);
    } while (!atomic_load_explicit(&stop, memory_order_acquire));
    return NULL;
}

// Hand off each volatile store and wait for its acknowledgement before writing again.
KEEP void count_up(long n) {
    for (long k = 0; k < n; k++) {
        progress = k;
        atomic_store_explicit(&phase, 1, memory_order_release);
        wait_for(&phase, 0);
    }
}
static void *watcher(void *arg) {
    int seen = 0;
    for (long k = 0; k < STEPS; k++) {
        wait_for(&phase, 1);
        if (progress == k) seen++;
        atomic_store_explicit(&phase, 0, memory_order_release);
    }
    moved = seen == STEPS;
    return NULL;
}
static void on_alarm(int s) { alarmed = 1; }
KEEP int wait_signal(void) { while (!alarmed) { } return 5; }
int main(void) {
    pthread_t t;
    write_pair(&shared, 0);
    if (pthread_create(&t, NULL, reader, NULL)) return 1;
    wait_for(&ready, 1);
    for (long k = 1; k <= 3000000; k++) write_pair(&shared, k);
    atomic_store_explicit(&stop, 1, memory_order_release);
    if (pthread_join(t, NULL)) return 1;

    if (pthread_create(&t, NULL, watcher, NULL)) return 1;
    count_up(STEPS);
    if (pthread_join(t, NULL)) return 1;

    if (signal(SIGALRM, on_alarm) == SIG_ERR) return 1;
    ualarm(20000, 0);
    int w = wait_signal();
    printf("bad %lu moved %d waited %d checked %d\n", bad, moved, w, checked > 0);
    return bad || !moved || w != 5 || !checked;
}
