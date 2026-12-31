#!/usr/bin/env python3
"""Writes src/abi/library.blood: how to call every function that this system's C headers declare.

The compiler lists the functions, and a C++ program that includes the same headers classifies the
types of each one. Keep GCC's spelling of long: on LP64 it can be a typedef like size_t.
"""
import collections
import os
import re
import subprocess
import sys
import tempfile
import textwrap

HEADERS = """aio alloca argp argz arpa/inet crypt ctype dirent dlfcn endian envz err errno error execinfo fcntl fenv
fmtmsg fnmatch fstab fts ftw getopt glob grp gshadow iconv ifaddrs inttypes langinfo libgen libintl link locale malloc math
mcheck mntent monetary mqueue net/if netdb netinet/ether netinet/in nl_types obstack poll printf pthread pty pwd re_comp regex
resolv sched search semaphore setjmp sgtty shadow signal spawn stdio stdio_ext stdlib string strings sys/acct sys/auxv sys/epoll
sys/eventfd sys/fanotify sys/file sys/fsuid sys/inotify sys/ioctl sys/ipc sys/klog sys/mman sys/mount sys/msg sys/personality
sys/prctl sys/ptrace sys/quota sys/random sys/reboot sys/resource sys/select sys/sem sys/sendfile sys/shm sys/signalfd sys/socket
sys/stat sys/statfs sys/statvfs sys/swap sys/syscall sys/sysinfo sys/syslog sys/time sys/timerfd sys/times sys/timex sys/uio
sys/utsname sys/vfs sys/wait sys/xattr syslog termios threads time uchar ucontext ulimit unistd utime utmp utmpx wchar wctype
wordexp""".split()

# The last one keeps the C++ library from replacing C's functions with overloaded ones.
DEFINES = "#define _GNU_SOURCE\n#define _LARGEFILE64_SOURCE\n#define _GLIBCXX_INCLUDE_NEXT_C_HEADERS\n"

CLASSIFY = r"""
#include <cstdio>
#include <string>
#include <type_traits>
template <class T, bool R> std::string letter() {
    using U = std::remove_cv_t<T>;
    if constexpr (std::is_void_v<U>) return "v";
    else if constexpr (std::is_same_v<U, const char *> && !R) return "s";
    else if constexpr (std::is_pointer_v<U> || std::is_reference_v<T> || std::is_null_pointer_v<U>) return "p";
    else if constexpr (std::is_same_v<U, float> || std::is_same_v<U, double> || std::is_same_v<U, long double>) return sizeof(U) == 4 ? "f" : sizeof(U) == 8 ? "d" : "D";
    else if constexpr (std::is_integral_v<U> || std::is_enum_v<U>) {
        if (sizeof(U) == 1 && R) return "b";
        bool is_signed = (U)-1 < (U)0;
        return sizeof(U) > 8 ? "?" : sizeof(U) == 8 ? (is_signed ? "l" : "z") : is_signed || sizeof(U) < 4 ? "i" : "u";
    } else if constexpr (std::is_class_v<U> || std::is_union_v<U>) return !std::is_trivially_copyable_v<U> || sizeof(U) > (R ? 0 : 16) ? "?" : sizeof(U) > 8 ? "z z" : "z";
    else return "?";
}
template <class R, class... A> std::string all() { std::string s = letter<R, true>(); ((s += " " + letter<A, false>()), ...); return s; }
template <class F> struct Signature;
template <class R, class... A> struct Signature<R(A...)> { static std::string text() { return all<R, A...>(); } };
template <class R, class... A> struct Signature<R(A...) noexcept> { static std::string text() { return all<R, A...>(); } };
template <class R, class... A> struct Signature<R(A..., ...)> { static std::string text() { return all<R, A...>() + " ~"; } };
template <class R, class... A> struct Signature<R(A..., ...) noexcept> { static std::string text() { return all<R, A...>() + " ~"; } };
template <class T> std::string name_of() {
    std::string s = __PRETTY_FUNCTION__;
    auto from = s.find("T = ") + 4;
    return s.substr(from, s.find_first_of(";]", from) - from);
}
template <class T, class = void> struct SizeOf { static constexpr size_t value = 0; };
template <class T> struct SizeOf<T, std::void_t<decltype(sizeof(T))>> { static constexpr size_t value = sizeof(T); };
/// What a pointer points to: `scalar|0|code`, `class|size|name`, or `none|0|-`. Takes up as many places as in `letter`.
template <class T> std::string target() {
    using U = std::remove_cv_t<T>;
    using P = std::remove_cv_t<std::remove_pointer_t<U>>;
    if constexpr (std::is_class_v<U> || std::is_union_v<U>) return SizeOf<U>::value > 8 ? "none|0|- none|0|-" : "none|0|-";
    else if constexpr (!std::is_pointer_v<U> || std::is_same_v<P, bool>) return "none|0|-";
    else if constexpr (std::is_integral_v<P>) return (sizeof(P) > 8 ? "none|0|-" : "scalar|0|" + std::string((P)-1 < (P)0 || std::is_same_v<P, char> ? "i" : "u") + std::to_string(sizeof(P) * 8));
    else if constexpr (std::is_same_v<P, float> || std::is_same_v<P, double>) return sizeof(P) == 4 ? "scalar|0|f32" : "scalar|0|f64";
    else if constexpr (std::is_pointer_v<P>) return std::is_same_v<std::remove_cv_t<std::remove_pointer_t<P>>, char> ? "scalar|0|text" : "scalar|0|pointer";
    else if constexpr (std::is_class_v<P> || std::is_union_v<P>) return "class|" + std::to_string(SizeOf<P>::value) + "|" + name_of<P>();
    else return "none|0|-";
}
template <class R, class... A> std::string targets() { std::string s = target<R>(); ((s += " " + target<A>()), ...); return s; }
template <class F> struct Targets;
template <class R, class... A> struct Targets<R(A...)> { static std::string text() { return targets<R, A...>(); } };
template <class R, class... A> struct Targets<R(A...) noexcept> { static std::string text() { return targets<R, A...>(); } };
template <class R, class... A> struct Targets<R(A..., ...)> { static std::string text() { return targets<R, A...>(); } };
template <class R, class... A> struct Targets<R(A..., ...) noexcept> { static std::string text() { return targets<R, A...>(); } };
#define show(name) printf("%s\t%s\t%s\n", #name, Signature<decltype(name)>::text().c_str(), Targets<decltype(name)>::text().c_str())
"""

# C++ declares two versions of these.
OVERLOADED = {"memchr": "p p i z", "memrchr": "p p i z", "rawmemchr": "p p i", "strchr": "p s i", "strrchr": "p s i", "strchrnul": "p s i", "strstr": "p s s",
              "strcasestr": "p s s", "strpbrk": "p s s", "index": "p s i", "rindex": "p s i", "basename": "p s", "wcschr": "p p i", "wcsrchr": "p p i",
              "wcschrnul": "p p i", "wcsstr": "p p p", "wcswcs": "p p p", "wcspbrk": "p p p", "wmemchr": "p p i z", "abs": "i i"}

# Compilers and old headers call these, but no header declares them.
UNDECLARED = {"__memcpy_chk": "p p p z z", "__memmove_chk": "p p p z z", "__mempcpy_chk": "p p p z z", "__memset_chk": "p p i z z", "__strcpy_chk": "p p s z",
              "__stpcpy_chk": "p p s z", "__strncpy_chk": "p p s z z", "__stpncpy_chk": "p p s z z", "__strcat_chk": "p p s z", "__strncat_chk": "p p s z z",
              "__xstat": "i i s p", "__lxstat": "i i s p", "__fxstat": "i i i p", "__xstat64": "i i s p", "__lxstat64": "i i s p", "__fxstat64": "i i i p",
              "__fxstatat": "i i i s p i", "__fxstatat64": "i i i s p i", "__xmknod": "i i s u p", "__cxa_atexit": "i p p p", "__cxa_finalize": "v p",
              "__cxa_thread_atexit_impl": "i p p p", "__stack_chk_fail": "v", "__chk_fail": "v", "__assert_fail": "v s s u s", "__tls_get_addr": "p p",
              "_Znwm": "p z", "_Znam": "p z", "_ZdlPv": "v p", "_ZdaPv": "v p", "_ZdlPvm": "v p z", "__cxa_allocate_exception": "p z",
              "__cxa_free_exception": "v p", "__cxa_throw": "v p p p", "__cxa_begin_catch": "p p", "__cxa_end_catch": "v", "__cxa_rethrow": "v",
              "__cxa_guard_acquire": "i p", "__cxa_guard_release": "v p", "__cxa_guard_abort": "v p", "__cxa_pure_virtual": "v", "_Unwind_Resume": "v p",
              "__gmon_start__": "v", "_ITM_deregisterTMCloneTable": "v p", "_ITM_registerTMCloneTable": "v p z", "__libc_start_main": "i p i p p p p p",
              "__gettimeofday64": "i p p", "__nanosleep64": "i p p", "__utimes64": "i s p"}

# What the pointers of those point to, where that is not in the table above.
POINTEES = {"strchr": "i8 - -", "strrchr": "i8 - -", "strchrnul": "i8 - -", "strstr": "i8 - -", "strcasestr": "i8 - -", "strpbrk": "i8 - -", "index": "i8 - -",
            "rindex": "i8 - -", "basename": "i8 -", "wcschr": "i32 i32 -", "wcsrchr": "i32 i32 -", "wcschrnul": "i32 i32 -", "wcsstr": "i32 i32 i32",
            "wcswcs": "i32 i32 i32", "wcspbrk": "i32 i32 i32", "wmemchr": "i32 i32 - -", "__strcpy_chk": "i8 i8 - -", "__stpcpy_chk": "i8 i8 - -",
            "__strncpy_chk": "i8 i8 - - -", "__stpncpy_chk": "i8 i8 - - -", "__strcat_chk": "i8 i8 - -", "__strncat_chk": "i8 i8 - - -", "__xstat": "- - - stat",
            "__lxstat": "- - - stat", "__fxstat": "- - - stat", "__xstat64": "- - - stat64", "__lxstat64": "- - - stat64", "__fxstat64": "- - - stat64",
            "__fxstatat": "- - - - stat -", "__fxstatat64": "- - - - stat64 -"}

# What `target` calls numbers and pointers, and their sizes.
SCALARS = {**{f"{sign}{bits}": bits // 8 for sign in "iu" for bits in (8, 16, 32, 64)}, "f32": 4, "f64": 8, "text": 8, "pointer": 8}


def available(headers):
    good = []
    for h in headers:
        source = DEFINES + "".join(f"#include <{x}.h>\n" for x in [*good, h])
        if subprocess.run(["gcc", "-w", "-fsyntax-only", "-xc", "-"], input=source.encode(), capture_output=True).returncode == 0:
            good.append(h)
    return "".join(f"#include <{h}.h>\n" for h in good)


def c_names(includes, sizes):
    """How C writes each structure that a pointer points to. Leaves out those that C++ knows by a name that C
    does not have."""
    tries = []
    for name in sizes:
        if re.fullmatch(r"\w+", name):
            public = name.lstrip("_")
            tries += [(name, f"struct {name}", f"struct {name} v;"), (name, public, f"{public} v; {name} *p = &v;"), (name, name, f"{name} v;")]
    source = DEFINES + includes + "void check(void) {\n"
    first = source.count("\n") + 1
    source += "\n".join(f"{{ {code} }}" for _, _, code in tries) + "\n}\n"
    done = subprocess.run(["gcc", "-Werror=incompatible-pointer-types", "-fmax-errors=0", "-fsyntax-only", "-xc", "-"], input=source, capture_output=True, text=True)
    bad = {int(m[1]) - first for m in re.finditer(r"^<stdin>:(\d+):\d+: error", done.stderr, re.M)}
    out = {"_IO_FILE": "FILE", "__dirstream": "DIR"}
    for k, (name, text, _) in enumerate(tries):
        if k not in bad:
            out.setdefault(name, text)
    return out


def write_pointees(out, pointees, names, sizes):
    # On 64-bit machines, these are the same as those without the number, which most sources use.
    size_of = {text: sizes.get(name, 0) for name, text in names.items()}
    for name, text in names.items():
        if text.endswith("64") and size_of.get(text[:-2]) == size_of[text]:
            names[name] = text[:-2]
    places = collections.defaultdict(list)
    for function, targets in pointees.items():
        for k, target in enumerate(targets):
            if target in SCALARS:
                places[target].append(f"{function}.{k}")
            elif target in names:
                places[names[target]].append(f"{function}.{k}")
    structures = sorted(t for t in places if t not in SCALARS)
    out.write("\n/// `type: function.position`: what the pointers of a function point to, where position 0 is the result. `text` is\n"
              "/// a `char *`, `pointer` some other pointer, and a number stands for a `structure`.\npriv const POINTEES: str = r#\"\n")
    for target in [*sorted(t for t in places if t in SCALARS), *structures]:
        head = f"{structures.index(target) if target in structures else target}: "
        out.write("\n".join(textwrap.wrap(" ".join(sorted(places[target])), 110, initial_indent=head, subsequent_indent=head, break_long_words=False, break_on_hyphens=False)) + "\n")
    out.write("\"#\n\npub const FILE: u8 = " + f"{structures.index('FILE')}\npub const STRUCTURES: u8 = {len(structures)}\n\n/// What C calls a structure of the library, and its size, or 0 if programs do not know that.\n"
              "pub fn structure(number: u8) -> (str, u64) {\n    match number {\n")
    for k, name in enumerate(structures):
        out.write(f"        {k} => (\"{name}\", {size_of.get(name, 0)})\n")
    out.write("        _ => (\"void\", 0)\n    }\n}\n")
# What the C library of 32-bit ARM adds: functions that compilers call for what a processor may lack, under the names of
# its ABI, and those of C++ whose names have the type of a size in them. `lift` has operations for most of the first.
ARM32_ONLY = {"__aeabi_memcpy": "v p p u", "__aeabi_memcpy4": "v p p u", "__aeabi_memcpy8": "v p p u", "__aeabi_memmove": "v p p u", "__aeabi_memmove4": "v p p u",
              "__aeabi_memmove8": "v p p u", "__aeabi_memset": "v p u i", "__aeabi_memset4": "v p u i", "__aeabi_memset8": "v p u i", "__aeabi_memclr": "v p u",
              "__aeabi_memclr4": "v p u", "__aeabi_memclr8": "v p u", "__aeabi_atexit": "i p p p", "__aeabi_read_tp": "p", "__aeabi_f2h": "u f", "__aeabi_h2f": "f u",
              "__aeabi_d2h": "u d", "__gnu_f2h_ieee": "u f", "__gnu_h2f_ieee": "f u", "__popcountsi2": "i u", "__popcountdi2": "i z", "__clzsi2": "i u", "__clzdi2": "i z",
              "__ctzsi2": "i u", "__ctzdi2": "i z", "__ffsdi2": "i l", "__paritysi2": "i u", "__bswapsi2": "u u", "__bswapdi2": "z z",
              "_Znwj": "p u", "_Znaj": "p u", "_ZdlPvj": "v p u", "_ZdaPvj": "v p u", "_ZnwjRKSt9nothrow_t": "p u p", "_ZnajRKSt9nothrow_t": "p u p",
              "__cxa_end_cleanup": "v", "__cxa_type_match": "i p p i p"}

# The same for i386, where compilers have functions of their own for numbers of 64 bits.
I386_ONLY = {"__divdi3": "l l l", "__moddi3": "l l l", "__udivdi3": "z z z", "__umoddi3": "z z z", "__divmoddi4": "l l l p", "__udivmoddi4": "z z z p", "__popcountsi2": "i u",
             "__popcountdi2": "i z", "__clzdi2": "i z", "__ctzdi2": "i z", "__ffsdi2": "i l", "_Znwj": "p u", "_Znaj": "p u", "_ZdlPvj": "v p u", "_ZdaPvj": "v p u",
             "_ZnwjRKSt9nothrow_t": "p u p", "_ZnajRKSt9nothrow_t": "p u p", "__cxa_type_match": "i p p i p"}

# The Darwin system libraries, not declared by the build machine's headers.
# libsyscall's panic accepts extra words but does not interpret the string as a format.
DARWIN_ONLY = {"__assert_rtn": "v s s i s", "__error": "p", "errc": "v i i F", "verrc": "v i i s p",
               "warnc": "v i F", "vwarnc": "v i s p", "panic": "v s ~", "humanize_number": "i p z q s i i"}

# The same as `CLASSIFY` without the C++ library, which few systems have for other machines.
CLASSIFY_NARROW = r"""
#include <type_traits>
template <class T, bool R> const char *letter() {
    using U = std::remove_cv_t<T>;
    if constexpr (std::is_void_v<U>) return "v";
    else if constexpr (std::is_same_v<U, const char *> && !R) return "s";
    else if constexpr (std::is_pointer_v<U> || std::is_reference_v<T> || std::is_null_pointer_v<U> || std::is_same_v<U, __builtin_va_list>) return "p";
    else if constexpr (std::is_same_v<U, float>) return "f";
    else if constexpr (std::is_same_v<U, double> || std::is_same_v<U, long double>) return sizeof(U) == 8 ? "d" : "D";
    else if constexpr (std::is_integral_v<U> || std::is_enum_v<U>) {
        if (sizeof(U) == 1 && R) return "b";
        bool is_signed = (U)-1 < (U)0;
        return sizeof(U) > 8 ? "?" : sizeof(U) == 8 ? (is_signed ? "l" : "z") : is_signed || sizeof(U) < 4 ? "i" : "u";
    } else if constexpr (std::is_class_v<U> || std::is_union_v<U>) return R || !std::is_trivially_copyable_v<U> || sizeof(U) > 16 || alignof(U) > 4 ? "?" : sizeof(U) > 12 ? "u u u u" : sizeof(U) > 8 ? "u u u" : sizeof(U) > 4 ? "u u" : "u";
    else return "?";
}
template <class R, class... A> void all(const char *name, const char *end) { printf("%s\t%s", name, letter<R, true>()); (printf(" %s", letter<A, false>()), ...); printf("%s\n", end); }
template <class F> struct Signature;
template <class R, class... A> struct Signature<R(A...)> { static void show(const char *name) { all<R, A...>(name, ""); } };
template <class R, class... A> struct Signature<R(A...) noexcept> { static void show(const char *name) { all<R, A...>(name, ""); } };
template <class R, class... A> struct Signature<R(A..., ...)> { static void show(const char *name) { all<R, A...>(name, " ~"); } };
template <class R, class... A> struct Signature<R(A..., ...) noexcept> { static void show(const char *name) { all<R, A...>(name, " ~"); } };
#define show(name) Signature<decltype(name)>::show(#name)
"""


class Narrow:
    """A machine whose words have 32 bits: how to build and run programs for it, and what its functions of 64-bit
    machines look like if their types are the usual ones."""
    def __init__(self, target, gcc, run, readelf, relocation, long_double, only):
        self.target, self.gcc, self.run, self.readelf, self.relocation, self.long_double, self.only = target, gcc, run, readelf, relocation, long_double, only

    def narrow(self, signature):
        return signature.translate(str.maketrans("lzLUD", "iuiu" + self.long_double))


ARM32 = Narrow("--target=arm-linux-gnueabihf", ["arm-linux-gnueabihf-gcc"], ["qemu-arm"], "arm-linux-gnueabihf-readelf", "R_ARM_ABS32", "d", ARM32_ONLY)
I386 = Narrow("-m32", ["gcc", "-m32"], [], "readelf", "R_386_32", "D", I386_ONLY)


def signatures_narrow(machine, names, defines, includes, d):
    """The signatures of `names` on `machine`."""
    version = subprocess.run(["g++", "-dumpversion"], capture_output=True, text=True, check=True).stdout.strip().split(".")[0]
    clang = ["clang++", machine.target, "-nostdinc++", "-isystem", f"/usr/include/c++/{version}", "-isystem", f"/usr/include/x86_64-linux-gnu/c++/{version}"]
    left = names
    while True:
        body = "\n".join(f"#undef {n}" for n in left) + "\nint main() {\n" + "\n".join(f"show({n});" for n in left) + "\n}\n"
        source = defines + "#include <stdio.h>\n" + includes + CLASSIFY_NARROW
        open(f"{d}/c.cc", "w").write(source + body)
        done = subprocess.run([*clang, "-std=c++17", "-O1", "-w", "-ferror-limit=0", "-fno-exceptions", "-fno-rtti", "-c", "-o", f"{d}/c.o", f"{d}/c.cc"], capture_output=True, text=True)
        first = (source + body).split("\n").index("int main() {") + 2
        bad = {left[int(m[1]) - first] for m in re.finditer(r"c\.cc:(\d+):\d+: error", done.stderr) if first <= int(m[1]) < first + len(left)}
        if not bad:
            break
        left = [n for n in left if n not in bad]
    if done.returncode != 0:
        sys.exit(done.stderr[:2000])
    subprocess.run([*machine.gcc, "-static", "-o", f"{d}/c", f"{d}/c.o"], check=True)
    return dict(line.split("\t") for line in subprocess.run([*machine.run, f"{d}/c"], capture_output=True, text=True, check=True).stdout.splitlines())


def names_in_files(machine, names, defines, includes, d):
    """What the linker knows `names` as, for those that a header renames."""
    open(f"{d}/n.c", "w").write(defines + includes + "\n".join(f"#undef {n}" for n in names) + "\nvoid *const all[] = {" + ", ".join(f"(void *){n}" for n in names) + "};\n")
    subprocess.run([*machine.gcc, "-fno-pic", "-w", "-c", "-o", f"{d}/n.o", f"{d}/n.c"], check=True)
    lines = subprocess.run([machine.readelf, "-rW", f"{d}/n.o"], capture_output=True, text=True, check=True).stdout.splitlines()
    symbols = [line.split()[-1] for line in lines if machine.relocation + " " in line]
    # A function that the header defines itself has no name there, only the section that it is in.
    return {n: s for n, s in zip(names, symbols, strict=True) if n != s and not s.startswith(".")}


def different(machine, wide, includes, d):
    """The functions of `machine` whose signature is not `narrow` of the one that they have in `wide`."""
    names = sorted(n for n in wide if n not in OVERLOADED and n not in UNDECLARED and not n.startswith("__isoc"))
    found = signatures_narrow(machine, names, DEFINES, includes, d)
    # Some are only declared for programs that check the size of what they write to.
    checked = [n for n in names if n.endswith("_chk") and n not in found]
    found.update(signatures_narrow(machine, checked, "#define _FORTIFY_SOURCE 3\n" + DEFINES, includes, d))
    # Programs that count seconds in 64 bits use other functions, which the headers give the same names.
    large = DEFINES + "#define _FILE_OFFSET_BITS 64\n#define _TIME_BITS 64\n"
    later = signatures_narrow(machine, names, large, includes, d)
    for name, symbol in names_in_files(machine, sorted(later), large, includes, d).items():
        found.setdefault(symbol, later[name])
    out = {}
    for name, signature in finished(found).items():
        if signature != machine.narrow(wide.get(name, "")):
            out[name] = signature
    out.update(machine.only)
    return out


def declarations(includes, d):
    """Result and argument spellings, before C++ loses the distinction between long and size_t."""
    names = {}
    for fortify in ("", "#define _FORTIFY_SOURCE 3\n"):
        open(f"{d}/a.c", "w").write(fortify + DEFINES + includes)
        subprocess.run(["gcc", "-O2", "-w", "-aux-info", f"{d}/a.txt", "-c", "-o", "/dev/null", f"{d}/a.c"], check=True)
        for line in open(f"{d}/a.txt"):
            if m := re.search(r"\*/ (?:extern|static)(.*?)(\w+) \(", line):
                args = line[m.end():].split(")", 1)[0]
                names.setdefault(m[2], [m[1].strip(), *args.split(", ")])
    return names


def mark_longs(signature, types):
    letters = signature.split()
    for i, (letter, spelling) in enumerate(zip(letters, types)):
        if letter == "l" and spelling == "long int":
            letters[i] = "L"
        elif letter == "z" and spelling == "long unsigned int":
            letters[i] = "U"
    return " ".join(letters)


def finished(found):
    """Leaves out what cannot be described, marks formats, and adds the names that the headers give some functions."""
    for name, signature in list(found.items()):
        if "?" in signature or signature.count(" ") > 14:
            del found[name]
            continue
        if signature.endswith("s ~") and re.search(r"printf|syslog|err|warn|argp_failure", name):
            signature = signature[:-3] + "F"
        if signature.endswith("s ~") and "scanf" in name:
            signature = signature[:-3] + "S"
        found[name] = signature
        # What the headers call these in the binary, depending on the C standard.
        if re.fullmatch(r"(v?[fs]?w?scanf|vs?w?scanf|(str|wcs)to(l|ul|ll|ull|imax|umax|q|uq)(_l)?)", name):
            found.setdefault("__isoc23_" + name, signature)
            if "scanf" in name:
                found.setdefault("__isoc99_" + name, signature)
    return found


def table(found):
    groups = collections.defaultdict(list)
    for name, signature in found.items():
        groups[signature].append(name)
    lines = []
    for signature in sorted(groups, key=lambda s: (s.count(" "), s)):
        lines += textwrap.wrap(" ".join(sorted(groups[signature])), 110, initial_indent=signature + ": ", subsequent_indent=signature + ": ", break_long_words=False, break_on_hyphens=False)
    return "\n".join(lines)


def write_narrow(out, arm, i386):
    # Both headers agree on the fixed-width types of the ILP32 library, also used by MIPS O32.
    # Keep D in the common signature: the target determines the precision of long double.
    common = {n: s for n, s in i386.items() if arm.get(n) == s.replace("D", "d")}
    for tag, functions in [("ILP32", common), ("ARM32", arm), ("I386", i386)]:
        # On a 32-bit target an eight-byte integer is unambiguously 64 bits, not a machine word.
        entries = {n: s.replace("l", "q").replace("z", "Q") for n, s in functions.items() if tag == "ILP32" or n not in common}
        out.write(f'\npriv const LIBRARY_{tag}: str = r#"\n{table(entries)}\n"#\n')


def main():
    with tempfile.TemporaryDirectory() as d:
        includes = available(HEADERS)
        types = declarations(includes, d)
        # Names that end like these exist only while compiling.
        names = sorted(n for n in types if n not in OVERLOADED and not re.search(r"^__builtin|_(alias|warn|nulldst|missing_mode|too_many_args|missing_mode_and_attr|wrong_number_of_args)$", n))
        found, pointees, sizes = {}, {}, {}
        for fortify in ("", "#define _FORTIFY_SOURCE 3\n"):
            left = list(names)
            while True:
                body = "\n".join(f"#undef {n}" for n in left) + "\nint main() {\n" + "\n".join(f"show({n});" for n in left) + "\n}\n"
                source = fortify + DEFINES + includes + CLASSIFY
                open(f"{d}/b.cc", "w").write(source + body)
                done = subprocess.run(["g++", "-std=c++17", "-O1", "-w", "-fmax-errors=0", "-o", f"{d}/b", f"{d}/b.cc"], capture_output=True, text=True)
                first = (source + body).split("\n").index("int main() {") + 2
                bad = {left[int(m[1]) - first] for m in re.finditer(r"b\.cc:(\d+):\d+: +(?:error|note: in expansion of macro|required from here)", done.stderr) if first <= int(m[1]) < first + len(left)}
                if not bad:
                    break
                left = [n for n in left if n not in bad]
            if done.returncode != 0:
                sys.exit(done.stderr[:2000])
            for line in subprocess.run([f"{d}/b"], capture_output=True, text=True, check=True).stdout.splitlines():
                name, signature, targets = line.split("\t")
                found[name] = mark_longs(signature, types[name])
                pointees[name] = []
                for target in targets.split():
                    kind, size, target = target.split("|")
                    pointees[name].append(target)
                    if kind == "class":
                        sizes[target] = int(size)
        found.update(OVERLOADED)
        found.update(UNDECLARED)
        found = finished(found)
        other = different(ARM32, found, includes, d)
        i386 = different(I386, found, includes, d)
    pointees.update({name: text.split() for name, text in POINTEES.items()})
    for name in list(pointees):
        for prefix in ("__isoc23_", "__isoc99_"):
            pointees.setdefault(prefix + name, pointees[name])
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "abi", "library.blood")
    with open(path, "w") as out:
        out.write("/// How to call the functions of the C library, written by tools/prototypes.py.\nnamespace abi\n\n/// `result parameters: names`, in the letters of `kind_of`: `~` after the last named\n/// parameter of a variadic function, and `F` or `S` for a format like that of printf or scanf.\npriv const LIBRARY: str = r#\"\n")
        out.write(table(found) + "\n\"#\n")
        write_pointees(out, {n: p for n, p in pointees.items() if n in found}, c_names(includes, sizes), sizes)
        write_narrow(out, other, i386)
        out.write(f'\npriv const LIBRARY_DARWIN: str = r#"\n{table(DARWIN_ONLY)}\n"#\n')
    print(f"{len(found)} functions, {len(other)} of their own for 32-bit ARM, {len(i386)} for i386")


if __name__ == "__main__":
    main()
