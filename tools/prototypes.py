#!/usr/bin/env python3
"""Writes abi/library.blood: how to call every function that this system's C headers declare.

The compiler lists the functions, and a C++ program that includes the same headers classifies the
types of each one, so nothing here has to parse C.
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
#define show(name) printf("%s\t%s\n", #name, Signature<decltype(name)>::text().c_str())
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
              "__cxa_guard_acquire": "i p", "__cxa_guard_release": "v p", "__cxa_guard_abort": "v p", "__cxa_pure_virtual": "v", "_Unwind_Resume": "v p"}


def available(headers):
    good = []
    for h in headers:
        source = DEFINES + "".join(f"#include <{x}.h>\n" for x in [*good, h])
        if subprocess.run(["gcc", "-w", "-fsyntax-only", "-xc", "-"], input=source.encode(), capture_output=True).returncode == 0:
            good.append(h)
    return "".join(f"#include <{h}.h>\n" for h in good)


# What the C library of 32-bit ARM adds: functions that compilers call for what a processor may lack, under the names of
# its ABI, and those of C++ whose names have the type of a size in them. `lift` has operations for most of the first.
ARM32_ONLY = {"__aeabi_memcpy": "v p p u", "__aeabi_memcpy4": "v p p u", "__aeabi_memcpy8": "v p p u", "__aeabi_memmove": "v p p u", "__aeabi_memmove4": "v p p u",
              "__aeabi_memmove8": "v p p u", "__aeabi_memset": "v p u i", "__aeabi_memset4": "v p u i", "__aeabi_memset8": "v p u i", "__aeabi_memclr": "v p u",
              "__aeabi_memclr4": "v p u", "__aeabi_memclr8": "v p u", "__aeabi_atexit": "i p p p", "__aeabi_read_tp": "p", "__aeabi_f2h": "u f", "__aeabi_h2f": "f u",
              "__aeabi_d2h": "u d", "__gnu_f2h_ieee": "u f", "__gnu_h2f_ieee": "f u", "__popcountsi2": "i u", "__popcountdi2": "i z", "__clzsi2": "i u", "__clzdi2": "i z",
              "__ctzsi2": "i u", "__ctzdi2": "i z", "__ffsdi2": "i l", "__paritysi2": "i u", "__bswapsi2": "u u", "__bswapdi2": "z z",
              "_Znwj": "p u", "_Znaj": "p u", "_ZdlPvj": "v p u", "_ZdaPvj": "v p u", "_ZnwjRKSt9nothrow_t": "p u p", "_ZnajRKSt9nothrow_t": "p u p",
              "__cxa_end_cleanup": "v", "__cxa_type_match": "i p p i p"}

# The same as `CLASSIFY` without the C++ library, which few systems have for other machines.
CLASSIFY_ARM32 = r"""
#include <type_traits>
template <class T, bool R> const char *letter() {
    using U = std::remove_cv_t<T>;
    if constexpr (std::is_void_v<U>) return "v";
    else if constexpr (std::is_same_v<U, const char *> && !R) return "s";
    else if constexpr (std::is_pointer_v<U> || std::is_reference_v<T> || std::is_null_pointer_v<U> || std::is_same_v<U, __builtin_va_list>) return "p";
    else if constexpr (std::is_same_v<U, float>) return "f";
    else if constexpr (std::is_same_v<U, double> || std::is_same_v<U, long double>) return "d";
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


def narrow(signature):
    """What a signature for 64-bit machines says where a word has 32 bits, if its types are the usual ones."""
    return signature.replace("l", "i").replace("z", "u").replace("D", "d")


def signatures_arm32(names, defines, includes, d):
    """The signatures of `names` on 32-bit ARM."""
    version = subprocess.run(["g++", "-dumpversion"], capture_output=True, text=True, check=True).stdout.strip().split(".")[0]
    clang = ["clang++", "--target=arm-linux-gnueabihf", "-nostdinc++", "-isystem", f"/usr/include/c++/{version}", "-isystem", f"/usr/include/x86_64-linux-gnu/c++/{version}"]
    left = names
    while True:
        body = "\n".join(f"#undef {n}" for n in left) + "\nint main() {\n" + "\n".join(f"show({n});" for n in left) + "\n}\n"
        source = defines + "#include <stdio.h>\n" + includes + CLASSIFY_ARM32
        open(f"{d}/c.cc", "w").write(source + body)
        done = subprocess.run([*clang, "-std=c++17", "-O1", "-w", "-ferror-limit=0", "-fno-exceptions", "-fno-rtti", "-c", "-o", f"{d}/c.o", f"{d}/c.cc"], capture_output=True, text=True)
        first = (source + body).split("\n").index("int main() {") + 2
        bad = {left[int(m[1]) - first] for m in re.finditer(r"c\.cc:(\d+):\d+: error", done.stderr) if first <= int(m[1]) < first + len(left)}
        if not bad:
            break
        left = [n for n in left if n not in bad]
    if done.returncode != 0:
        sys.exit(done.stderr[:2000])
    subprocess.run(["arm-linux-gnueabihf-gcc", "-static", "-o", f"{d}/c", f"{d}/c.o"], check=True)
    return dict(line.split("\t") for line in subprocess.run(["qemu-arm", f"{d}/c"], capture_output=True, text=True, check=True).stdout.splitlines())


def names_in_files(names, defines, includes, d):
    """What the linker knows `names` as, for those that a header renames."""
    open(f"{d}/n.c", "w").write(defines + includes + "\n".join(f"#undef {n}" for n in names) + "\nvoid *const all[] = {" + ", ".join(f"(void *){n}" for n in names) + "};\n")
    subprocess.run(["arm-linux-gnueabihf-gcc", "-w", "-c", "-o", f"{d}/n.o", f"{d}/n.c"], check=True)
    lines = subprocess.run(["arm-linux-gnueabihf-readelf", "-rW", f"{d}/n.o"], capture_output=True, text=True, check=True).stdout.splitlines()
    symbols = [line.split()[-1] for line in lines if "R_ARM_ABS32" in line]
    return {n: s for n, s in zip(names, symbols, strict=True) if n != s}


def arm32(wide, includes, d):
    """The functions of 32-bit ARM whose signature is not `narrow` of the one that they have in `wide`."""
    names = sorted(n for n in wide if n not in OVERLOADED and n not in UNDECLARED and not n.startswith("__isoc"))
    found = signatures_arm32(names, DEFINES, includes, d)
    # Programs that count seconds in 64 bits use other functions, which the headers give the same names.
    large = DEFINES + "#define _FILE_OFFSET_BITS 64\n#define _TIME_BITS 64\n"
    later = signatures_arm32(names, large, includes, d)
    for name, symbol in names_in_files(sorted(later), large, includes, d).items():
        found.setdefault(symbol, later[name])
    out = {}
    for name, signature in finished(found).items():
        if signature != narrow(wide.get(name, "")):
            out[name] = signature
    out.update(ARM32_ONLY)
    return out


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


def main():
    with tempfile.TemporaryDirectory() as d:
        includes = available(HEADERS)
        names = set()
        for fortify in ("", "#define _FORTIFY_SOURCE 3\n"):
            open(f"{d}/a.c", "w").write(fortify + DEFINES + includes)
            subprocess.run(["gcc", "-O2", "-w", "-aux-info", f"{d}/a.txt", "-c", "-o", "/dev/null", f"{d}/a.c"], check=True)
            for line in open(f"{d}/a.txt"):
                if m := re.search(r"\*/ (?:extern|static).*?(\w+) \(", line):
                    names.add(m[1])
        # Names that end like these exist only while compiling.
        names = sorted(n for n in names if n not in OVERLOADED and not re.search(r"^__builtin|_(alias|warn|nulldst|missing_mode|too_many_args|missing_mode_and_attr|wrong_number_of_args)$", n))
        found = {}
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
                name, signature = line.split("\t")
                found[name] = signature
        found.update(OVERLOADED)
        found.update(UNDECLARED)
        found = finished(found)
        other = arm32(found, includes, d)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "abi", "library.blood")
    with open(path, "w") as out:
        out.write("/// How to call the functions of the C library, written by tools/prototypes.py.\nnamespace abi\n\n/// `result parameters: names`, in the letters of `kind_of`: `~` after the last named\n/// parameter of a variadic function, and `F` or `S` for a format like that of printf or scanf.\npriv const LIBRARY: str = r#\"\n")
        out.write(table(found) + "\n\"#\n")
        out.write("\n/// The ones that 32-bit ARM has, or that are not the same there with 32 bits for each `long`.\npriv const LIBRARY_ARM32: str = r#\"\n")
        out.write(table(other) + "\n\"#\n")
    print(f"{len(found)} functions, {len(other)} of their own for 32-bit ARM")


main()
