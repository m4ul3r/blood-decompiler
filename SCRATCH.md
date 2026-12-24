# bloodcomp: working notes

A disassembler and decompiler for ELF, PE and Mach-O files, written in Blood. The original
round-trip targets are x86-64 and ARM64 ELF. Whole programs, among them Python 3.12, git, Perl, OpenSSL
and Vim, were decompiled to C, compiled again, and then did what the originals do. For ARM64, that
goes for Bash, Perl, OpenSSL, SQLite and 85 more.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood build -o target/bloodcomp
target/bloodcomp funcs FILE                  # also finds functions in stripped files
target/bloodcomp disasm FILE [NAME...]       # NAME can be an address
target/bloodcomp modes FILE                  # ARM, Thumb and data ranges
target/bloodcomp signatures FILE [NAME...]   # DWARF, PDB or inferred prototypes
target/bloodcomp decompile FILE --pdb PATH [NAME...]  # use a matching local Windows PDB
target/bloodcomp structs FILE [NAME...]      # record definitions and field offsets
target/bloodcomp decompile FILE [NAME...]    # for reading, including named fields
target/bloodcomp fragments FILE [NAME...]    # individual C definitions and entry addresses
target/bloodcomp unit FILE [NAME...]         # C translation unit, without debug-type guesses
target/bloodcomp ir FILE NAME...             # the form in between, for debugging
```

The reader accepts linked ELF on x86-64, i386, ARM64, ARM32 (ARM and Thumb) and MIPS32
(both byte orders), PE32/PE32+ and Mach-O, including supported slices of universal files.
Use `signatures` and `structs` with a function name to see what was recovered for that
function. `structs` without a name also lists unreferenced source records. Fixed accesses
at compatible offsets can establish an inferred prefix, not a complete size or original
member names. `gap_` bytes are unknown. Indexed arrays and conflicting accesses are not
evidence of a record. These are reading aids, not a promise of recompilation on new targets.

On PE files, `funcs`, `disasm`, `signatures`, `structs`, `ir` and `decompile` look for
the CodeView file name and then `IMAGE.pdb` alongside `IMAGE.exe` or `IMAGE.dll`. The
build machine's directories are ignored. The GUID and age must match. A bad automatic
match warns and falls back to normal analysis; an explicit `--pdb PATH` fails instead.
`--no-pdb` disables the search. No symbol server or Windows installation is needed.

The reader follows unchanged pointers across direct calls and returns. Compatible field
observations can therefore give a wrapper and its callees one shared record. Passing the
address of a member, indexing an array or finding overlapping scalar widths is not enough.
On ARM32, a logical parameter can span core registers and the stack or several VFP lanes;
large structure results can use a hidden destination. Stripped projections are guesses.
For Cortex-M code that switches to an external stack and restores the saved
core registers, `cortex_m_sp`, `cortex_m_lr` and `cortex_m_r` show the guest
register state. These writes do not change the C program's native stack.
Stack expressions without sufficient evidence still carry a diagnostic.

## Layout

| Path | What it does |
| --- | --- |
| `x86/` | Opcode maps as text (`tables`, `evex` for AVX-512), decoder, Intel-syntax printer |
| `arm64/` | ARM64 decoder, printer, and which registers an instruction reads and writes |
| `arm32/`, `mips/` | ARM/Thumb and MIPS32 instruction decoders and printers |
| `elf/` | ELF, PE and Mach-O loading, sections, symbols, relocations, imports and function bounds |
| `dwarf/` | Source prototypes and layouts from embedded debug info |
| `pdb/` | Native MSF 7, procedure and public symbols, CodeView types and field lists |
| `cfg/` | Basic blocks, tail calls, functions that never return; `discover` finds functions that nothing lists |
| `ir/` | SSA graph; `simplify` (identities only), `settle` (phis), `demand` (drops bits nothing needs), `divide` (division by constants), `flags`, `packed` (SSE lanes), `tidy` (blocks) |
| `abi/` | Calling convention, `printf` formats, system calls (`tools/syscalls.py` writes them); `library` has 2,498 prototypes (`tools/prototypes.py`) |
| `lift/` | Machine code to IR: stack (`frame`, `slots`), `call`, `variadic`, jump tables (`jumps`), `integer`, `vector` with `across` and `newer` (AVX, FMA, AES, SHA), `x87`, `special` (system calls, atomics); `learn` infers signatures over the call graph, with `trails` and `results` for what comes back, `world` keeps them, `schedule` spreads the work over threads |
| `lift/arm64*` | The same for ARM64's instructions: `arm64` (integers, memory), `_float`, `_vector`, `_crypto`, `_atomic` (and system calls), `_call`, `_frame`. All that comes after is shared |
| `emit/` | IR to C: control flow (`flow`, `tree`), variables (`plan`), `types`, `roles`, `expr`, `data`, whole files (`unit`); `listing` prints the disassembly |
| `tests/` | C functions for the round trip. `results.c` has callers that the decompiler does not get to see, `system.c` system calls and threads' variables, `threads.c` atomics and spinning, `arm64_*.c` what only ARM64 has |
| `tools/` | The checks below |

## Checks

```sh
blood check && blood test && blood lint
tools/compare_objdump.py /tmp/bloodcomp FILE...               # disassembly against objdump
tools/roundtrip.py /tmp/bloodcomp tests/*.c                   # decompile, recompile, compare behavior
tools/roundtrip.py --random 150 --seed 1 /tmp/bloodcomp       # the same on generated functions
tools/roundtrip.py --interfaces 200 --seed 1 /tmp/bloodcomp   # functions that hand each other small structures
tools/instructions.py > i.c && tools/roundtrip.py --partial /tmp/bloodcomp i.c   # every vector instruction (--integer: the others)
tools/libm.py /tmp/bloodcomp                                  # the math library, bit by bit
tools/rebuild.py /tmp/bloodcomp /usr/bin/xxd -o /tmp/xxd --run 'xxd /etc/hostname'
tools/check_helpers.py                                        # each helper compiles without the others
```

For ARM32 hard-float tests use `gcc-arm-linux-gnueabihf` and `qemu-arm`.
The differential runner executes only your trusted source fixtures and their
rebuilt versions, comparing return bits and buffer contents. Use fixed-width
types in the `//@` descriptions: `long` is 32 bits on ARM32.

```sh
tools/roundtrip.py --arch arm32 --builds 'gcc -O2 -mthumb,gcc -O2 -marm' target/bloodcomp tests/arm32.c
```

For ARM64, these need `gcc-aarch64-linux-gnu`, Clang and `qemu-aarch64`:

```sh
tools/roundtrip.py --arch arm64 /tmp/bloodcomp tests/*.c      # also with --random
tools/arm64_instructions.py > i.c && tools/roundtrip.py --arch arm64 --builds 'gcc -O1' /tmp/bloodcomp i.c   # --vectors: NEON
tools/rebuild.py /tmp/bloodcomp ROOT/usr/bin/xxd -o /tmp/xxd --root ROOT --run 'xxd /etc/hostname'   # ROOT has the libraries
```

`roundtrip.py` tells "partial" (the output admits a gap) from "WRONG" (it looks complete and is
not). Only the second kind is a bug to chase. `--builds` takes other compilers and options, for
example `'gcc -O3 -march=znver3'`. `tools/libm.py` found nine errors that no other check showed.
Two failures are expected there: `jnl` and `scalbl` use x87 in ways that have no model.

### Isolated functions and DecBench

`fragments` marks each extracted definition with `// Function: NAME @ 0xADDRESS`.
Use a name or an exact entry address. A Thumb address may include the state bit.
In stripped Thumb code a supplied start can split an estimated range, but not a
sized symbol, inline data, a wide instruction or an IT block. Unmatched addresses
are reported, never replaced with the enclosing function. `local_` offsets are
hexadecimal distances below the incoming stack pointer. `unknown_` externs and
`UNMODELLED` comments identify missing information.

Use a separate unpacked [DecBench sample kit](https://github.com/Noelo-Lab/decbench#compete-externally).
The runner reads only `functions.json`'s public addresses and stripped binaries.
Never execute kit binaries. Use the kit's packager separately. A local score with
the matching dataset, DecBench and its Rust Joern parser is not a leaderboard submission.

```sh
tools/evalkit.py target/bloodcomp KIT
tools/scorekit.py DATASET KIT/results.zip -o target/scores.json
```

### Comparing stripped files

Use a separate directory in `target/` per sample. Keep the original as `full` and use `strip --strip-all
-o stripped full` there (the target's `strip` for other architectures). With `pyelftools`, the two
headless Python APIs, `GHIDRA_INSTALL_DIR` and a build of the revision under test:

```sh
for tool in bloodcomp ghidra binja; do
    python3 tools/compare/collect.py "$tool" target/bin/*/stripped --binary target/bloodcomp
done
python3 tools/compare/score.py target/bin/* > target/results.csv
```

The CSV compares `.text` entries against sized function symbols and instruction boundaries against
`objdump`. An unmatched start is not necessarily spurious. Signature and text comparisons use only
functions all three rendered. Warnings are tool-specific; neither short output nor a clean listing
proves correct behavior. For timing and peak memory, run one input per process.

## Decisions

- The output must never be silently wrong. What has no model prints as `UNMODELLED("...")`, which
  stops the program, and what cannot be traced as `UNDEFINED` or a `// Note:`. Arguments and results
  too many are harmless, missing ones are not.
- `decompile` is for reading and may guess that data is text. `unit` is exact: it keeps data byte for
  byte, in assembly, with labels, and leaves in `rax` what the original does.
- `unit` declares everything it reads through pointers `volatile` and keeps loads in their order
  (`Func.keeps_order`). Another thread or a signal handler may change memory between two reads, and
  then the C compiler must not merge them. This costs 0 to 30 % of the speed.
- The first lines of a unit say how to compile it: `-fno-strict-overflow
  -fno-delete-null-pointer-checks -fno-strict-aliasing`, and for programs with a fixed address the
  link options. Nothing marks the addresses in the data of those, so the data has to stay in place.
- Units include no library headers, because programs define functions with the names those declare.
- Code without a purpose does not survive a compiler. That argument decides what is an argument, a
  result or an outgoing stack slot, except where an instruction may be there for its flags.
- Callers decide what a function returns, and how many words it takes on the stack. Its own code counts if nobody
  calls it. Guesses never confirm each other.
- That code shows a result by what it leaves: an instruction that writes a register which nothing reads again on the way
  to a return is there for the caller (`lift/trails`). A copy counts, too, if the code could have read the register that
  it came from, and so does a sign extension to 64 bits when only the lower half is read. What was put in a register
  before a call that leaves it alone may just be an argument, so that only counts if nothing else shows a result.
  The stack protector's check leaves a zero for nobody.
- `unit` returns more than callers in the file ask for where the code may have put it there, since other files can ask
  for it. `decompile` does so only for functions without callers.
- Records inferred from accesses are `packed` and `may_alias`: other pointers can reach the same bytes as another type.
- C has no pointer that runs from a register argument into those on the stack, although a structure can be split that
  way on 32-bit ARM. Such functions copy both into one array `frame`.
- On 32-bit ARM, `__aeabi_ldivmod` and `__aeabi_uldivmod` return four words. C only leaves those in registers
  as a vector, so units declare such functions with `pcs("aapcs")` and `vector_size(16)`.
- What a call leaves in a register that holds no result is unknown. Where ways through the function meet, it
  only counts if an instruction has moved it: a path that needs it otherwise does not exist.
- Jump tables: the check closest to the jump wins. Without one, entries count as long as they lead
  into the same function, and a note says so.
- The x87 register stack is resolved while lifting, so `st(i)` is an ordinary variable. The control
  word is followed through loops; where it stays unknown, the instruction has no model.
- `abi.Convention` says how the machines differ: registers, what calls keep, where arguments go. Code
  that asks for the machine itself is rare outside `lift/arm64*`, `arm64/` and `cfg/arm64`.
- `ldxr` and `stxr` have no counterpart in C. `stxr` is a compare-and-swap with the value that the last
  `ldxr` loaded, which differs only if another thread changes the value and then puts it back.
- On ARM64, a vector register is a number, the lower half of one with 128 bits, or eight bytes. It
  counts as a whole one if a function made both halves or uses both, not if it passes them on:
  functions that call each other in circles would convince each other.
- ARM64 units need `-fsigned-char -ffp-contract=off`, which their first lines say, too.
- Nodes that nothing needs become 0, so nothing may find them by their old content (`Func.forget`).
- Walks over expressions have to visit each node once. They are graphs, and grow exponentially when
  read as trees.
- Instructions are recognized by their name, except those with an EVEX prefix: masks, rounding and
  512 bits do not show in the name, so `Lifter.insn` turns them away first. AVX-512 is decoded but
  has no model, because neither this CPU nor QEMU can run it to check one.

## Known gaps

- No model for AVX-512, SHA-512, most of MMX, shadow stacks, `lahf`, `rcl`/`rcr` by `cl`, `fptan`,
  `fsincos` and BCD.
- `_Complex long double` results (two x87 values), and structures by value with more than 16 bytes
  that callers copy with AVX (they print a note).
- ARM64: no model for SVE, SME, `fcmla`, products of matrices and dot products beyond v8.2, memory tags,
  `cpy`/`set`, and flags as a number (`mrs nzcv`). Assembly that jumps from one function into the
  middle of another (AES and SHA-3 in OpenSSL) comes out in pieces, with notes.
- No separate dSYM, split DWARF, legacy PDB or OMAP address translation. Public symbols
  without a type supply names, not prototypes. Unresolved source types and bit-fields can
  leave gaps. Aggregate layouts not represented by the ABI model retain machine-level output.
- i386 uses cdecl, Windows x64 uses positional registers, and MIPS32 uses O32. Other conventions,
  MIPS16, microMIPS and Release 6 are outside the current instruction and ABI models.
- C++ exceptions: landing pads are not connected to the code that throws.
- Statically linked programs do not rebuild (`busybox`: `main` is not found).
- Which of two "not a number" values an operation returns can differ, since C leaves it open.
- Large functions get notes about left-over registers that mean nothing.
- A part of a result does not show if it is an argument that the function leaves where it was, or that it also reads
  itself, unless something in the file uses it. `roundtrip.py --interfaces` finds one such function in about 500 on
  x86-64 and ARM64 and in about 3,000 on ARM32, all among those that only another library calls.
- `decompile` and `fragments` often show a result where the source has `void`: something is left in the register, and
  no caller says that it is not wanted. In 213 such functions from 18 stripped x86-64 programs, this happened to 105.
