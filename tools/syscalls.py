#!/usr/bin/env python3
"""Writes abi/syscalls.blood: the name of each Linux system call and how many arguments it takes.

usage: syscalls.py KERNEL_HEADERS > abi/syscalls.blood

KERNEL_HEADERS is a directory such as /usr/src/linux-headers-6.8.0-155.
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


def table(path):
    text = open(path).read()
    rows = {}
    for name, number in re.findall(r"#define __NR(?:3264)?_(\w+)\s+(\d+)", text):
        if name in ("syscalls", "arch_specific_syscall", "syscalls_max") or name.endswith("time64"):
            continue
        count = COUNTS.get(RENAMED.get(name, name), KNOWN.get(name))
        if name in KNOWN:
            count = KNOWN[name]
        if count is None:
            print(f"no arguments known for {name}", file=sys.stderr)
            count = 6
        rows.setdefault(int(number), f"{number} {name} {count}")
    return "\n".join(rows[n] for n in sorted(rows))


print('''/// The system calls of Linux: number, name, and how many arguments each takes. Written by
/// tools/syscalls.py from the headers of the kernel.
namespace abi

priv const SYSCALLS_X86: str = r#"''')
print(table("/usr/include/x86_64-linux-gnu/asm/unistd_64.h"))
print('''"#

priv const SYSCALLS_ARM64: str = r#"''')
print(table(f"{root}/include/uapi/asm-generic/unistd.h"))
print('''"#

/// The name of system call `number`, and how many arguments it takes. The numbers of ARM64 are different.
pub fn syscall(number: u64, is_arm: bool) -> Option<(str, u64)> {
    let start = "$number "
    let table: view str = if is_arm { SYSCALLS_ARM64 } else { SYSCALLS_X86 }
    for line in table.lines() {
        if !line.starts_with(start) { continue }
        let words = line.split(" ")
        return .Some((words[1].clone(), std.num.parse_u64(words[2]) ?? 6))
    }
    .None
}''')
