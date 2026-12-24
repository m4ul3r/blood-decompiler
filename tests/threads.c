// A program whose threads and signal handler watch each other's memory. It only ends, and only prints the
// same, if a rebuilt one uses memory as often and in the same order:
//
//     gcc -O2 -pthread -o /tmp/threads tests/threads.c
//     tools/rebuild.py /tmp/bloodcomp /tmp/threads -o /tmp/rebuilt --run 'PATH=$PATH:/tmp; threads'
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#define KEEP __attribute__((noinline))
#ifdef __aarch64__
#define PAUSE() __asm__ volatile("yield")
#else
#define PAUSE() __builtin_ia32_pause()
#endif
struct seq { atomic_uint version; volatile long a, b; };
static struct seq shared; static atomic_int ready, stop; static volatile sig_atomic_t alarmed; static long checked; static volatile int phase; static volatile long progress;
KEEP void wait_for(atomic_int *p, int v) { while (atomic_load_explicit(p, memory_order_acquire) != v) PAUSE(); }
KEEP long read_pair(struct seq *s) { unsigned v; long a, b; do { v = atomic_load_explicit(&s->version, memory_order_acquire); a = s->a; b = s->b; atomic_thread_fence(memory_order_acquire); } while ((v & 1) || atomic_load_explicit(&s->version, memory_order_relaxed) != v); return b - a; }
KEEP void write_pair(struct seq *s, long k) { unsigned v = atomic_load_explicit(&s->version, memory_order_relaxed); atomic_store_explicit(&s->version, v + 1, memory_order_relaxed); atomic_thread_fence(memory_order_release); s->a = k; s->b = k + 7; atomic_store_explicit(&s->version, v + 2, memory_order_release); }
KEEP void count_up(long n) { for (long k = 0; k < n; k++) progress = k; phase = 2; }
static void *reader(void *arg) { wait_for(&ready, 1); long bad = 0; while (!atomic_load_explicit(&stop, memory_order_relaxed)) { if (read_pair(&shared) != 7) bad++; checked++; } return (void *)bad; }
static void *watcher(void *arg) { long seen = 0, last = -1; while (phase == 0) { } while (phase == 1) { long now = progress; if (now != last) { seen++; last = now; } } return (void *)(seen > 3 ? 1L : 0L); }
static void on_alarm(int s) { alarmed = 1; }
KEEP int wait_signal(void) { while (!alarmed) { } return 5; }
int main(void) {
    pthread_t t, u; void *bad = 0, *moved = 0; shared.b = 7;
    pthread_create(&t, 0, reader, 0); pthread_create(&u, 0, watcher, 0);
    atomic_store(&ready, 1); for (long k = 0; k < 3000000; k++) write_pair(&shared, k); atomic_store(&stop, 1);
    phase = 1; count_up(60000000); pthread_join(t, &bad); pthread_join(u, &moved);
    signal(SIGALRM, on_alarm); ualarm(20000, 0); int w = wait_signal();
    printf("bad %ld moved %ld waited %d checked %d\n", (long)bad, (long)moved, w, checked > 0); return 0;
}
