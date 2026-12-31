// The same variable indexes two independent byte buffers with different origins.
#define KEEP __attribute__((noinline))
typedef unsigned long count_t;
KEEP count_t append_bytes(char *out, count_t limit, count_t start, const char *src) {
    if (!out || start >= limit) return start;
    count_t i = start;
    if (src) {
        char c = src[0];
        if (c && i < limit - 1) {
            do {
                out[i++] = c;
                c = src[i - start];
            } while (c && i != limit - 1);
        }
    }
    out[i] = 0;
    return i;
}

// End and cursor really are pointers, even when a comparison is unsigned.
KEEP char *cursor_end(char *out, char *end, const char *src) {
    if (out < end) {
        while (out != end - 1 && *src) *out++ = *src++;
        *out = 0;
    }
    return out;
}

//@ ulong checked_append u8* ulong ulong u8*
KEEP count_t checked_append(char *out, count_t limit, count_t start, char *src) {
    src[31] = 0;
    return append_bytes(out, limit & 31, start & 63, src);
}

//@ ulong checked_cursor u8* ulong u8*
KEEP count_t checked_cursor(char *out, count_t size, char *src) {
    src[31] = 0;
    return (count_t)(cursor_end(out, out + (size & 31), src) - out);
}
