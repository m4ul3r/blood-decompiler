#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define NI __attribute__((noinline))

NI int add(int a, int b) { return a + b; }
NI int max3(int a, int b, int c) { int m = a; if (b > m) m = b; if (c > m) m = c; return m; }
NI int sum_to(int n) { int s = 0; for (int i = 0; i < n; i++) s += i; return s; }
NI int sum_array(const int *a, int n) { int s = 0; for (int i = 0; i < n; i++) s += a[i]; return s; }
NI unsigned gcd(unsigned a, unsigned b) { while (b) { unsigned t = a % b; a = b; b = t; } return a; }
NI int count_char(const char *s, char c) { int n = 0; while (*s) { if (*s == c) n++; s++; } return n; }
NI int classify(int x) {
    switch (x) { case 1: return 10; case 2: return 25; case 3: return 31; case 4: return 47; case 5: return 58; case 6: return 62; default: return -1; }
}
NI int in_range(int x, int lo, int hi) { return x >= lo && x < hi; }
NI long fact(long n) { return n <= 1 ? 1 : n * fact(n - 1); }
NI void bubble(int *a, int n) {
    for (int i = 0; i < n; i++) for (int j = 0; j + 1 < n - i; j++) if (a[j] > a[j + 1]) { int t = a[j]; a[j] = a[j + 1]; a[j + 1] = t; }
}
NI int div10(int x) { return x / 10; }
NI int greet(const char *name) { char buf[64]; snprintf(buf, sizeof buf, "hello %s", name); puts(buf); return (int)strlen(buf); }

int main(int argc, char **argv) {
    int v[5] = {5, 3, 1, 4, 2};
    bubble(v, 5);
    printf("%d %d %d %d\n", add(1, 2), max3(1, 5, 3), sum_to(10), sum_array(v, 5));
    printf("%u %d %d %d %ld %d %d\n", gcd(12, 18), count_char("banana", 'a'), classify(argc), in_range(argc, 0, 5), fact(5), div10(123), greet(argv[0]));
    return 0;
}
