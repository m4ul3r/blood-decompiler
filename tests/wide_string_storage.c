// Fixed-width code units for tools/roundtrip.py: see roundtrip.c for the //@ lines.
// The first command and the two messages reach their users through pointers.
extern int wcscmp(const int *, const int *);
extern int strcmp(const char *, const char *);

static const int attach[] = { 'b', 'i', 'n', 'd', 0 };
static const int different[] = { 'b', 'i', 'r', 'd', 0 };
static const int *const remaining[] = { different, 0 };

__attribute__((noinline)) int match_command(const int *input) {
    const int *name = attach;
    int k = 0;
    do {
        if (!wcscmp(name, input)) return k + 1;
        name = remaining[k++];
    } while (name);
    return 0;
}

//@ i32 command_code i32
int command_code(int key) {
    int input[] = { 'b', 'i', key & 1 ? 'r' : 'n', key & 2 ? 't' : 'd', 0 };
    return match_command(input);
}

struct event { int code; const int *message; };
static const int first[] = { 'n', 'o', ' ', 'f', 'i', 'r', 's', 't', 0 };
static const int last[] = { 'n', 'o', ' ', 'l', 'a', 's', 't', 0 };

__attribute__((noinline)) int first_event(struct event *out, int ok) {
    if (ok) return 0;
    out->code = 1;
    out->message = first;
    return -1;
}

__attribute__((noinline)) int last_event(struct event *out, int ok) {
    if (ok) return 0;
    out->code = 2;
    out->message = last;
    return -2;
}

//@ i32 event_code i32
int event_code(int key) {
    struct event e;
    int rc = key & 1 ? first_event(&e, 0) : last_event(&e, 0);
    return rc * 300 + e.code * 10 + e.message[3];
}

// A genuine one-character text sent to a byte reader.
//@ i32 is_letter str
int is_letter(const char *s) { return strcmp(s, "b") == 0; }
