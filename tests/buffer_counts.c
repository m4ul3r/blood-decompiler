// The data pointer, not either of the two sizes, is the base of the byte store.
#include <stddef.h>
#include <stdlib.h>
extern void *reallocarray(void *, size_t, size_t);
#define KEEP __attribute__((noinline))

struct buffer { size_t capacity, length; char *data; };

KEEP int add_byte(struct buffer *b, int c) {
    if (c == -1) return 1;
    size_t need = b->length + 1;
    if (!need) return 0;
    if (b->length == b->capacity) {
        size_t grow = b->capacity * 2;
        char *data = need < grow ? realloc(b->data, grow) : NULL;
        if (!data) {
            data = reallocarray(b->data, need, 1);
            if (!data) return 0;
            grow = need;
        }
        b->capacity = grow;
        b->data = data;
    }
    b->data[b->length++] = (char)c;
    return 1;
}

KEEP struct buffer *read_bytes(struct buffer *b, const int *input) {
    while (*input != -1 && *input != '\n') {
        if (!add_byte(b, *input++)) return NULL;
    }
    return add_byte(b, 0) ? b : NULL;
}

struct span { char *begin, *current, *end; };
KEEP int next_byte(struct span *s) {
    if (s->current == s->end) return -1;
    return (unsigned char)*s->current++;
}
KEEP int put_byte(char **cursor, int c) {
    *(*cursor)++ = (char)c;
    return c + 1;
}

//@ i32 walk_bytes i32
int walk_bytes(int c) {
    char text[3];
    struct span s = {text, text, text + 3};
    for (int i = 0; i < 3; ++i) put_byte(&s.current, (c & 255) + i);
    s.current = s.begin;
    int sum = 0, byte;
    while ((byte = next_byte(&s)) >= 0) sum += byte;
    return sum;
}

//@ i32 short_line i32
int short_line(int c) {
    char text[3];
    struct buffer b = {sizeof text, 0, text};
    int input[] = {c & 255, 7, -1};
    if (!read_bytes(&b, input)) return -1;
    return (int)b.length + (unsigned char)b.data[0] + b.data[b.length - 1];
}
