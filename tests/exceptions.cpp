// C++ exceptions, for tools/roundtrip.py: see roundtrip.c for what the `//@` lines mean.
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <functional>
#include <map>
#include <memory>
#include <new>
#include <stdexcept>
#include <string>
#include <typeinfo>
#include <vector>

#define TEST extern "C"
#define KEEP __attribute__((noinline))

// What happened, in order.
static thread_local uint64_t story;
static KEEP void note(uint64_t what) { story = story * 1000003 + what; }
struct Trace { int id; explicit Trace(int id) : id(id) { note(id); } Trace(const Trace &t) : id(t.id + 100) { note(id); } ~Trace() { note(-id); } };

struct Error { long code; explicit Error(long code) : code(code) {} virtual ~Error() {} virtual long what() const { return code; } };
struct Fatal : Error { using Error::Error; long what() const override { return code * 2; } };
struct Mark { long mark = 7; virtual ~Mark() {} };
struct Both : Mark, Fatal { explicit Both(long code) : Fatal(code) {} };

static KEEP long raise(int kind, long value) {
    switch (kind & 15) {
    case 1: throw value;
    case 2: throw (int)value;
    case 3: throw Error(value);
    case 4: throw Fatal(value);
    case 5: throw Both(value);
    case 6: throw std::runtime_error("runtime");
    case 7: throw std::out_of_range("range");
    case 8: throw "text";
    case 9: throw new Error(value);
    case 10: throw (unsigned char)value;
    case 11: throw 2.5 * (value % 1000);
    }
    return value + 1;
}

//@ u64 by_type i32 i64
TEST uint64_t by_type(int kind, long value) {
    story = 1;
    Trace outer(1);
    try {
        Trace inner(2);
        long r = raise(kind, value);
        note(r);
    }
    catch (long v) { note(v); }
    catch (int v) { note(v * 3); }
    catch (const Mark &m) { note(m.mark); }
    catch (const Fatal &e) { note(e.what()); }
    catch (Error e) { note(e.what() + 5); }
    catch (const std::logic_error &e) { note(e.what()[0]); }
    catch (const std::exception &e) { note(e.what()[1]); }
    catch (const char *text) { note(text[2]); }
    catch (Error *e) { note(e->code); delete e; }
    catch (double d) { note((uint64_t)(int64_t)(d * 8)); }
    catch (...) { note(99); }
    return story;
}

static KEEP long middle(int kind, long value) {
    Trace t(3);
    try { return raise(kind, value) * 2; }
    catch (int v) { note(v); if (v & 1) throw; return v; }
    catch (Fatal &e) { note(e.code); throw Error(e.code + 1); }
}
//@ u64 passes_through i32 i64
TEST uint64_t passes_through(int kind, long value) {
    story = 2;
    try { note(middle(kind, value)); }
    catch (Error &e) { note(e.what()); }
    catch (int v) { note(v + 50); }
    catch (...) { note(5); }
    return story;
}

//@ u64 in_loop i32 i64
TEST uint64_t in_loop(int kinds, long value) {
    story = 3;
    int left = 5;
    for (int i = 0; i < 8; i++) {
        Trace t(i + 10);
        try {
            if (i == 5 && (kinds & 1)) continue;
            note(raise(kinds >> i, value + i));
            if (i == 6) break;
        }
        catch (long v) { if (--left < 0) return story; note(v); continue; }
        catch (std::exception &) { note(left); }
        catch (...) { if (left == 3) goto out; left--; }
        note(i);
    }
out:
    return story + left;
}

// Constructors that fail halfway, alone and in arrays.
struct Part { Trace t; Part(int id, int limit) : t(id) { if (id > limit) throw (long)id; } };
struct Whole { Part a, b; Trace c; Part d; Whole(int limit) : a(1, limit), b(2, limit), c(3), d(4, limit) { note(1000); } ~Whole() { note(2000); } };
struct Counted { static thread_local int next, limit; Trace t; Counted() : t(next++) { if (next > limit) throw Error(next); } };
thread_local int Counted::next, Counted::limit;
//@ u64 half_built i32
TEST uint64_t half_built(int limit) {
    story = 4;
    try { Whole w(limit & 7); note(5); } catch (long v) { note(v); }
    try { std::unique_ptr<Whole> w(new Whole(limit >> 3 & 7)); note(6); } catch (long v) { note(v); }
    Counted::next = 1;
    Counted::limit = (limit >> 6 & 7) + 1;
    try { Counted *all = new Counted[5]; note(7); delete[] all; } catch (Error &e) { note(e.code); }
    return story;
}

// The library throws, too.
//@ u64 from_library i32 i32
TEST uint64_t from_library(int k, int size) {
    story = 5;
    std::vector<int> v{1, 2, 3, 4, 5};
    std::string s = "hello, this one is not short";
    std::map<int, std::string> m{{1, "one"}, {2, "two"}};
    try { note(v.at(k & 7)); note(s.at((unsigned)k % 40)); note(m.at(k & 3).size()); note(s.substr((unsigned)size % 40).size()); }
    catch (std::out_of_range &) { note(8); }
    try { std::unique_ptr<char[]> p(new char[size < 0 ? (size_t)1 << 62 : (size_t)(size & 1023)]); note(9); }
    catch (std::bad_alloc &) { note(10); }
    try { note(std::stoi(k & 1 ? "12x" : "x12")); } catch (std::invalid_argument &) { note(11); }
    Error *e = k & 2 ? new Fatal(3) : new Error(4);
    try { note(dynamic_cast<Fatal &>(*e).code); } catch (std::bad_cast &) { note(12); }
    delete e;
    return story;
}

// Arguments and results of every kind, for calls that can throw.
struct Large { long a[5]; double d; };
struct Small { long a; int b; };
static KEEP long many(int k, long a, double b, long c, float d, long e, long f, long g, long h, long double i, Large l, int j, double x1, double x2, double x3, double x4, double x5, double x6, double x7, double x8) {
    if (k & 1) throw a + g;
    return a + (long)b * 2 + c * 3 + (long)d * 5 + e * 7 + f * 11 + g * 13 + h * 17 + (long)i * 19 + l.a[k & 3] * 23 + (long)l.d * 29 + j * 31 + (long)(x1 + x2 * 2 + x3 * 3 + x4 * 4 + x5 * 5 + x6 * 6 + x7 * 7 + x8 * 8);
}
static KEEP Small small_one(int k, long a) { if (k & 2) throw k; return {a, k}; }
static KEEP Large large_one(int k, long a) { if (k & 4) throw Error(a); return {{a, k, a + k, a - k, 5}, 2.5}; }
static KEEP double number(int k, float f) { if (k & 8) throw f; return f * 1.5; }
static KEEP long double long_number(int k, double f) { if (k & 16) throw f; return (long double)f + 1; }
static KEEP int counted(int k, const char *kinds, ...) {
    va_list list;
    va_start(list, kinds);
    double sum = 0;
    for (; *kinds; kinds++) sum = sum * 3 + (*kinds == 'd' ? va_arg(list, double) : va_arg(list, int));
    va_end(list);
    if (k & 32) throw (int)sum;
    return (int)sum * 2;
}
//@ u64 every_kind i32 i32 u8
TEST uint64_t every_kind(int k, int seed, unsigned char u) {
    story = 6;
    long a = seed;
    double b = u * 0.25;
    try { note(many(k, a, b, 3, 4.5f, 5, 6, a * 7, 8, b + 9, Large{{1, a, 3, 4, 5}, 6.5}, 10, 1, b, 3, 4, 5, 6, 7, b)); } catch (long v) { note(v); }
    try { Small s = small_one(k, a); note(s.a + s.b); } catch (int v) { note(v); }
    try { Large l = large_one(k, a); note(l.a[0] + l.a[2] * 3 + (long)l.d); } catch (Error &e) { note(e.code); }
    try { note((long)(number(k, u) * 4)); } catch (float f) { note((long)f); }
    try { note((long)(long_number(k, b) * 4)); } catch (double f) { note((long)f); }
    try { note(counted(k, "idid", 1, b, u, 2.5)); } catch (int v) { note(v); }
    return story;
}

// Through pointers to functions, virtual methods and other frames.
struct Task { virtual ~Task() {} virtual long run(long v) = 0; };
struct Good : Task { long run(long v) override { return v * 3; } };
struct Bad : Task { long run(long v) override { throw Error(v); } };
static KEEP long call(const std::function<long(long)> &f, long v) { Trace t(20); return f(v) + 1; }
//@ u64 through_pointers i32 i64
TEST uint64_t through_pointers(int k, long v) {
    story = 7;
    std::unique_ptr<Task> task(k & 1 ? (Task *)new Bad : (Task *)new Good);
    for (int i = 0; i < 2; i++) {
        try { note(i ? call([&](long x) { return task->run(x + k); }, v) : task->run(v)); } catch (Error &e) { note(e.what()); }
    }
    return story;
}

// Kept for later, nested in each other, and thrown while cleaning up is under way.
struct Careful { ~Careful() { try { raise(3, 8); } catch (Error &e) { note(e.code); } } };
//@ u64 kept i32 i64
TEST uint64_t kept(int k, long v) {
    story = 8;
    std::exception_ptr later;
    try { Careful c; raise(k, v); } catch (...) { later = std::current_exception(); note(std::uncaught_exceptions()); }
    if (later) {
        try { std::rethrow_exception(later); }
        catch (Error &e) { note(e.what()); }
        catch (std::exception &e) { note(e.what()[0]); }
        catch (Error *e) { note(e->code); delete e; }
        catch (...) { note(13); }
    }
    try {
        try { raise(k | 1, v); } catch (...) { std::throw_with_nested(std::runtime_error("outside")); }
    } catch (std::exception &e) {
        note(e.what()[3]);
        try { std::rethrow_if_nested(e); } catch (long x) { note(x); } catch (Error *x) { note(x->code); delete x; } catch (...) { note(14); }
    }
    return story;
}

// A static variable whose first initialization fails.
static KEEP int once(int k) { static int tries; if (++tries % 3) throw tries; return k; }
//@ i32 lazy i32
TEST int lazy(int k) { for (int i = 0; i < 4; i++) { try { static thread_local int value = once(k & 1); return value + 100 * i; } catch (int) { } } return -1; }

static KEEP long whole_function(int k, long v) try { Trace t(30); return raise(k, v); } catch (long x) { return x * 5; } catch (Error &e) { return e.what(); }
//@ u64 function_body i32 i64
TEST uint64_t function_body(int k, long v) { story = 9; try { note(whole_function(k, v)); } catch (Error *e) { delete e; } catch (...) { note(15); } return story; }

// Objects that a function puts where its caller says, because copying them is not enough: with a pointer to
// themselves, and also those of less than two words.
struct Own {
    Own *self; long value;
    Own(long v) : self(this), value(v) {}
    Own(const Own &o) : self(this), value(o.value) {}
    ~Own() { note(self == this); }
};
struct Named { virtual ~Named() {} virtual std::string name(int k) const { if (k & 8) throw k; return k & 1 ? "short" : "a name that does not fit in there"; } };
struct Renamed : Named { std::string name(int k) const override { return "not " + Named::name(k + 1); } };
static KEEP Own own(int k, long v) { if (k == 3) throw v; return Own(v); }
static KEEP std::string joined(int k, const std::string &a) { if (k & 4) throw Error(k); return a + std::to_string(k); }
static KEEP std::unique_ptr<int> made(int k) { if (k & 1) return nullptr; return std::unique_ptr<int>(new int(k)); }
static KEEP std::string passed_on(int k, const std::string &a) { note(k); return joined(k + 1, a); }

//@ u64 by_place i32 i64
TEST uint64_t by_place(int k, long v) {
    story = 9;
    try { Own o = own(k & 3, v); note(o.value); note(o.self == &o); } catch (long x) { note(x); }
    try {
        std::string s = joined(k & 7, "it is ");
        note(s.size()); note(s[s.size() - 1]);
        std::string t = passed_on(k & 1, s);
        note(t.size()); note(t[5]);
        s = t;
        note(s.size());
    } catch (Error &e) { note(e.code); }
    std::unique_ptr<int> p = made(k & 63);
    if (p) note(*p);
    Named plain; Renamed other;
    const Named *n = k & 2 ? &plain : &other;
    try { std::string s = n->name(k & 15); note(s.size()); note(s[3]); } catch (int x) { note(x + 77); }
    return story;
}
