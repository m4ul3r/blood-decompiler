#include <stdint.h>
#include <string.h>
#include <wchar.h>

//@ i32 wide_choice u32
int wide_choice(unsigned pick) {
    return wcscmp(pick & 1 ? L"bind" : L"b\u00e9", L"bind");
}

static const wchar_t x[] = L"abcde";
static const wchar_t y[] = L"fghij";
static const wchar_t *const words[] = { x, y };
static const char *const letters[] = { "a", "f" };

//@ i32 counted_wide_table u32
int counted_wide_table(unsigned pick) {
    return memcmp(words[pick & 1] + 2, L"cde", 4 * sizeof(wchar_t));
}

//@ i32 narrow_letter_table str u32
int narrow_letter_table(const char *word, unsigned pick) {
    return strcmp(word, letters[pick & 1]);
}

static const unsigned char left[] = { 'a', 0 };
static const unsigned char right[] = { 'a', 0 };
static const unsigned char *const distinct[] = { left, right };

//@ i32 same_text_address u32 u32
int same_text_address(unsigned first, unsigned second) {
    return distinct[first & 1] == distinct[second & 1];
}
