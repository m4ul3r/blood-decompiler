#!/usr/bin/env python3
"""Writes src/abi/syscalls.blood: the name of each Linux system call and how many arguments it takes.

usage: syscalls.py KERNEL_HEADERS > src/abi/syscalls.blood

KERNEL_HEADERS is a directory such as /usr/src/linux-headers-6.8.0-155. This also needs the headers of the
cross compiler for 32-bit ARM, and those of the C library for i386.
"""
import re
import sys

root = sys.argv[1]
declared = open(f"{root}/include/linux/syscalls.h").read()
declared = re.sub(r"/\*.*?\*/", "", declared, flags=re.S)
COUNTS = {}
for name, args in re.findall(r"asmlinkage long sys_(\w+)\s*\(([^)]*)\)", declared):
    args = " ".join(args.split())
    # Some have a different order of arguments on some machines, but always the same number.
    COUNTS.setdefault(name, 0 if args in ("void", "") else args.count(",") + 1)
# The number keeps its name when the function behind it gets a new one, and some are not declared there.
RENAMED = {
    "stat": "newstat", "fstat": "newfstat", "lstat": "newlstat", "uname": "newuname", "umount2": "umount", "sendfile": "sendfile64",
    "fadvise64": "fadvise64", "newfstatat": "newfstatat", "sync_file_range2": "sync_file_range",
}
KNOWN = {
    "mmap": 6, "rt_sigreturn": 0, "fork": 0, "vfork": 0, "clone": 5, "execve": 3, "arch_prctl": 2, "modify_ldt": 3, "iopl": 1, "ioperm": 3,
    "uselib": 1, "_sysctl": 1, "create_module": 2, "get_kernel_syms": 1, "query_module": 5, "nfsservctl": 3, "getpmsg": 5, "putpmsg": 5,
    "afs_syscall": 5, "tuxcall": 3, "security": 3, "set_thread_area": 1, "get_thread_area": 1, "epoll_ctl_old": 4, "epoll_wait_old": 4,
    "vserver": 5, "readahead": 3, "sync_file_range": 4, "fallocate": 4, "lookup_dcookie": 3, "map_shadow_stack": 3, "clone3": 2, "fstatat": 4,
}
# On 32-bit ARM, a number of 64 bits takes two registers, and the first of them has to be an even one.
KNOWN_ARM32 = {
    "pread64": 6, "pwrite64": 6, "truncate64": 4, "ftruncate64": 4, "readahead": 5, "arm_fadvise64_64": 6, "arm_sync_file_range": 6, "sync_file_range2": 6,
    "fallocate": 6, "_llseek": 5, "mmap2": 6, "fanotify_mark": 6, "lookup_dcookie": 4, "stat64": 2, "lstat64": 2, "fstat64": 2, "fstatat64": 4, "statfs64": 3,
    "fstatfs64": 3, "fcntl64": 3, "sigreturn": 0, "sigsuspend": 3, "sigaction": 3, "ugetrlimit": 2, "_newselect": 5, "send": 4, "recv": 4, "nice": 1,
    "bdflush": 2, "cacheflush": 3, "set_tls": 1, "get_tls": 0, "breakpoint": 0, "usr26": 0, "usr32": 0, "pciconfig_iobase": 3, "pciconfig_read": 5, "pciconfig_write": 5,
}
# On i386 it takes two of them as well, but any two. Some of the first system calls get their arguments in memory, and the
# last line has those that the kernel never had.
KNOWN_I386 = {
    "pread64": 5, "pwrite64": 5, "truncate64": 3, "ftruncate64": 3, "readahead": 4, "fadvise64": 5, "fadvise64_64": 6, "sync_file_range": 6,
    "mmap": 1, "select": 1, "umount": 1, "waitpid": 3, "oldstat": 2, "oldfstat": 2, "oldlstat": 2, "stime": 1, "signal": 2, "sgetmask": 0, "ssetmask": 1,
    "oldolduname": 1, "olduname": 1, "readdir": 3, "socketcall": 2, "ipc": 6, "vm86old": 1, "vm86": 2,
    "break": 0, "stty": 0, "gtty": 0, "ftime": 0, "prof": 0, "lock": 0, "mpx": 0, "ulimit": 0, "profil": 0, "idle": 0,
}


def table(path, known, pattern=r"#define __NR(?:3264)?_(\w+)\s+(\d+)", skipped=re.compile("time64$")):
    text = open(path).read()
    rows = {}
    for name, number in re.findall(pattern, text):
        if name in ("syscalls", "arch_specific_syscall", "syscalls_max") or (skipped and skipped.search(name)):
            continue
        # Those that came with 64-bit times take as many arguments as the old ones.
        name_of_old = re.sub("_time64$|64$", "", name) if name.endswith("time64") else name
        count = known.get(name, COUNTS.get(RENAMED.get(name, name), COUNTS.get(name_of_old, COUNTS.get(re.sub("32$", "", name)))))
        if count is None:
            print(f"no arguments known for {name}", file=sys.stderr)
            count = 6
        rows.setdefault(int(number), f"{number} {name} {count}")
    return "\n".join(rows[n] for n in sorted(rows))


print('''/// The system calls of Linux: number, name, and how many arguments each takes. Written by
/// tools/syscalls.py from the headers of the kernel.
namespace abi

priv const SYSCALLS_X86: str = r#"''')
print(table("/usr/include/x86_64-linux-gnu/asm/unistd_64.h", KNOWN))
print('''"#

priv const SYSCALLS_ARM64: str = r#"''')
print(table(f"{root}/include/uapi/asm-generic/unistd.h", KNOWN))
print('''"#

/// The last five are not in the ordinary range: only this processor has them.
priv const SYSCALLS_ARM32: str = r#"''')
print(table("/usr/arm-linux-gnueabihf/include/asm/unistd-eabi.h", KNOWN | KNOWN_ARM32, r"#define __NR_(\w+)\s+\(__NR_SYSCALL_BASE \+ (\d+)\)", None))
for k, name in enumerate(("breakpoint", "cacheflush", "usr26", "usr32", "set_tls", "get_tls")):
    print(f"{0xf0001 + k} {name} {KNOWN_ARM32[name]}")
print('''"#

priv const SYSCALLS_I386: str = r#"''')
print(table("/usr/include/x86_64-linux-gnu/asm/unistd_32.h", KNOWN | KNOWN_ARM32 | KNOWN_I386, skipped=None))
print('''"#

/// The name of system call `number`, and how many arguments it takes. Each machine has its own numbers.
pub fn Convention.syscall(c: Convention, number: u64) -> Option<(str, u64)> {
    let start = "$number "
    let table: view str = if c.style == .Cdecl { SYSCALLS_I386 } else if c.is_narrow() { SYSCALLS_ARM32 } else if c.registers == 32 { SYSCALLS_ARM64 } else { SYSCALLS_X86 }
    for line in table.lines() {
        if !line.starts_with(start) { continue }
        let words = line.split(" ")
        return .Some((words[1].clone(), std.num.parse_u64(words[2]) ?? 6))
    }
    .None
}''')
