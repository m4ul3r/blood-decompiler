# bloodcomp: working notes

A disassembler and decompiler for x86-64, ARM64 and Cortex-M ELF files, written in Blood. The question it
answers: can Blood carry such a tool? Yes. Whole programs, among them Python 3.12, git, Perl, OpenSSL
and Vim, were decompiled to C, compiled again, and then did what the originals do. For ARM64, that
goes for Bash, Perl, OpenSSL, SQLite and 85 more.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch                            # once, in a new clone
blood build -o /tmp/bloodcomp
/tmp/bloodcomp funcs FILE                  # also finds functions in stripped files
/tmp/bloodcomp disasm FILE [NAME...]       # x86-64 with AVX-512, and ARM64; NAME can be an address
/tmp/bloodcomp decompile FILE [NAME...]    # for reading
/tmp/bloodcomp fragments FILE [NAME...]    # individual C definitions with addresses and local externs
/tmp/bloodcomp unit FILE [NAME...]         # one C file that compiles, with all data
/tmp/bloodcomp ir FILE NAME...             # the form in between, for debugging
```

`funcs` and named `decompile`, `fragments`, `disasm` and `ir` queries reuse a disk cache
when `/proc/self/exe` is available. It keeps the x86-64 and ARM64 discovery scan per
image, and answers per command and ordered list of roots: adding a caller can change a
callee's signature. Changing the input bytes or rebuilding the tool invalidates those
entries. Whole-file exports and `unit` bypass it. Use `bloodcomp --no-cache COMMAND FILE ...`
to skip reads and writes, or set `BLOODCOMP_CACHE_DIR` to an absolute directory (default
`$XDG_CACHE_HOME` or `~/.cache`). The private `bloodcomp/` subdirectory can contain
decompiled text. It is safe to remove.

## Layout

| Path | What it does |
| --- | --- |
| `x86/` | Opcode maps as text (`tables`, `evex` for AVX-512), decoder, Intel-syntax printer |
| `arm64/` | ARM64 decoder, printer, and which registers an instruction reads and writes |
| `elf/` | Sections, symbols with versions, relocations (IFUNC, thread-local slots), function bounds from `.eh_frame` |
| `thumb/` | Thumb and Thumb-2 decoder and printer for Cortex-M, including scalar VFP |
| `cfg/` | Basic blocks, tail calls, functions that never return; `discover` finds functions that nothing lists |
| `ir/` | SSA graph; `simplify` (identities only), `settle` (phis), `demand` (drops bits nothing needs), `divide` (division by constants), `flags`, `packed` (SSE lanes), `tidy` (blocks), `memory`, `alias` and `clobber` (which writes each load can see) |
| `abi/` | Calling convention, `printf` formats, system calls (`tools/syscalls.py` writes them); `library` has 2,495 prototypes and what their pointers point to (`tools/prototypes.py`) |
| `lift/` | Machine code to IR: stack (`frame`, `slots`), `call`, `variadic`, jump tables (`jumps`), `integer`, `vector` with `across` and `newer` (AVX, FMA, AES, SHA), `x87`, `special` (system calls, atomics); `effects` (calls that write no memory); `endings` (what a function leaves behind for its result); `learn` infers signatures over the call graph, `world` keeps them, `schedule` spreads the work over threads |
| `lift/arm64*` | The same for ARM64's instructions: `arm64` (integers, memory), `_float`, `_vector`, `_crypto`, `_atomic` (and system calls), `_call`, `_frame`. All that comes after is shared |
| `lift/thumb*` | Cortex-M registers, memory, arithmetic, calls and AAPCS stack frames |
| `emit/` | IR to C: control flow (`flow`, `loops`, `tree`), variables (`plan`, `objects`), `types`, `prototypes` and `arguments` (types across calls), `roles`, `expr`, `data`, whole files (`unit`); `listing` prints the disassembly |
| `tests/` | C functions for the round trip. `loops.c` and `locals.c` are for `--readable`, `system.c` has system calls and threads' variables, `threads.c` atomics and spinning, `arm64_*.c` what only ARM64 has |
| `tools/` | The checks below |

## Checks

```sh
blood check && blood test && blood lint
tools/compare_objdump.py /tmp/bloodcomp FILE...               # disassembly against objdump
tools/functions.py /tmp/bloodcomp PROGRAM...                  # strips programs with symbols, counts functions found, missed and made up
tools/roundtrip.py /tmp/bloodcomp tests/*.c                   # decompile, recompile, compare behavior
tools/roundtrip.py --readable /tmp/bloodcomp tests/*.c        # the same for `fragments`, also with --arch arm64
tools/roundtrip.py --random 150 --seed 1 /tmp/bloodcomp       # the same on generated functions
tools/instructions.py > i.c && tools/roundtrip.py --partial /tmp/bloodcomp i.c   # every vector instruction (--integer: the others)
tools/libm.py /tmp/bloodcomp                                  # the math library, bit by bit
tools/rebuild.py /tmp/bloodcomp /usr/bin/xxd -o /tmp/xxd --run 'xxd /etc/hostname'
tools/check_helpers.py                                        # each helper compiles without the others
```

For ARM64, these need `gcc-aarch64-linux-gnu`, Clang and `qemu-aarch64`:

```sh
tools/roundtrip.py --arch arm64 /tmp/bloodcomp tests/*.c      # also with --random
tools/arm64_instructions.py > i.c && tools/roundtrip.py --arch arm64 --builds 'gcc -O1' /tmp/bloodcomp i.c   # --vectors: NEON
tools/rebuild.py /tmp/bloodcomp ROOT/usr/bin/xxd -o /tmp/xxd --root ROOT --run 'xxd /etc/hostname'   # ROOT has the libraries
```

Every pull request gets the first of these (`.github/workflows/checks.yml`), without `lint`, which still has
advice. They run on a machine of our own, in a sandbox that `ci/setup-runner.sh` installs. Never approve a
workflow run for a fork without reading its changes: it would run on that machine.

`roundtrip.py` tells "partial" (the output admits a gap) from "WRONG" (it looks complete and is
not). Only the second kind is a bug to chase. `--builds` takes other compilers and options, for
example `'gcc -O3 -march=znver3'`. `tools/libm.py` found nine errors that no other check showed.
Two failures are expected there: `jnl` and `scalbl` use x87 in ways that have no model.

For the arguments of calls on Cortex-M, with `arm-none-eabi-gcc`, Clang and `qemu-arm`:

```sh
tools/thumb_calls.py /tmp/bloodcomp --verbose                 # generated functions: count arguments, run both versions
tools/thumb_calls.py OLD NEW --seed 2 --callers               # fails if a function got worse. Also with --plain
```

## DecBench

Use the [external sample kit](https://github.com/Noelo-Lab/decbench#compete-externally).
The kit includes malware. Never run its binaries. Use a fresh unpacked kit:

```sh
kit=decbench-evalkit-sample-set
tools/evalkit.py /tmp/bloodcomp "$kit"
python3 "$kit/package.py"
```

Only the stripped binaries and public addresses go to `bloodcomp`. It emits `fragments`:
each function has an address marker and declares the other functions, unknown inputs and
data it refers to. These are for analysis and recompilation in isolation, not linking.
`local_` names give the distance below the entry stack pointer in hex. Check the notes
and `UNMODELLED` markers: coverage and successful compilation do not imply correctness.

For a local comparison install DecBench and its Rust Joern parser, GCC and
`arm-none-eabi-gcc`. Use a matching [dataset](https://huggingface.co/datasets/noelo-lab/decbench-dataset)
download with `configs/sample-set/manifest.json`, `binaries/` and `pipeline_data/source_cfgs/`.
Scoring is a separate step; it uses the published graphs (not rebuilt translation units)
and DecBench's text-only type matching. Missing targets do not earn points.

```sh
tools/scorekit.py DATASET "$kit/results.zip" -o scores.json
```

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
- Callers decide whether a function returns two words, and how many words it takes on the stack. Its
  own code only counts if nobody calls it. Guesses never confirm each other.
- Jump tables: the check closest to the jump wins. Without one, entries count as long as they lead
  into the same function, and a note says so.
- To take something else for a function cuts the one around it in two, which is worse than to miss one. For
  `cfg/discover`, only calls, the startup code and what the file says are certain. Any other address is judged by what
  the code does with it, or with the table that holds it (`cfg/follow`). If it jumps there, or takes the length of the
  code from there on, this is a label. If it puts the address somewhere out of sight, the code from the last start
  before the address up to the next one decides: this is a label if that code also jumps through a register. An address
  at an odd place between two functions at multiples of 16 only counts if a function gets it or it is called, and in an
  image at a fixed place not if only a table holds it. On ARM64 nothing is followed, so all addresses there are out of
  sight. In an image at a fixed place, a number only counts as an address if code ends before it. Where the file does
  not say where a function ends (`Function.estimated`), that moves when another one is found behind it.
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
- C cannot switch stacks. Where Cortex-M code copies an incoming pointer to `sp` and then reloads all of
  `r4` to `r11` from another one, `lift/thumb_restore` writes the new registers to `cortex_m_sp`,
  `cortex_m_lr` and `cortex_m_r[0..12]`, and leaves the C frame alone. Any other such move of `sp` keeps
  its note. `cortex_m_entry_stack` stands for the value of `sp` when the function started.
- On Cortex-M, what a `push` stores from `r0` to `r3` along with the return address is room on the stack, not
  an argument. GCC and Clang name those registers to align the stack or to reserve some of it, and store
  arguments with separate instructions. The value only counts if the function computed it for nothing else,
  or if callers set the register and nothing else explains the room. While calls are guessed, something
  undefined stands for the rest (`Lifter.reserve`). Loads still find the register.
- AAPCS32 has all arguments without a name in one array, so `lift/register_save` recognizes a variadic function
  by where that is and not by its prologue: the function saves the other registers right below the arguments
  on the stack, and takes the address of the first one. A structure that arrives in registers and on the
  stack looks the same and works the same. The end of a local array can be there, too, but loops only
  compare with that or walk down from it.
- Under AAPCS32, a number of 64 bits starts at an even register or word, and the one before that may never be
  set. The arguments of a call only go on after it if the code stored more for this very call
  (`Outgoing.stored`), because what earlier calls got is still on the stack.
- `emit/tree` only removes a `goto` when every path still runs the same statements. It duplicates a
  tail only if that returns a name or a constant. Conditions and selects made after planning use
  `Func.fresh`, because an interned node may already be a variable that is assigned later.
- On ARM64 the first argument arrives in the register for results, so `return a` and no result can be the same
  code. `unit` then returns the argument, but only if no number can be the result: one in `v0` may have
  another use as well. A constant that also fills the upper half of `v0` is part of a vector, not a number.
- `ir/memory` versions all of memory at once: every store, call and unmodelled instruction makes a version.
  It is a side table that any change to blocks, statements or nodes makes wrong. `ir/alias` compares byte
  ranges, and `ir/clobber` finds the last version that can have changed what a load reads. `bloodcomp ir`
  shows both (`; m3 from m1`), and prints `! memory:` where the table fails its own check.
- That a load finds the same value elsewhere is not enough to move it: another thread or a device can see
  the order. `emit/plan` moves loads only past stores where one of the two is the function's own stack,
  and past calls that write nothing (`lift/effects`). It never merges loads, because reading shared
  memory twice can be a bug that has to show. `emit/forward` replaces loads from the own stack by a
  number or a parameter that was stored there. None of this applies to `unit` (`Func.keeps_order`).
- Readable output (`decompile`, `fragments`) may guess where `unit` may not: `emit/loops` moves the test of a turned
  loop back to its start and counts what walks along an array, `lift/endings` finds results that are only left
  over, `emit/arguments` finds parameters that are only an `int` or a `bool`, and `emit/objects` splits the stack
  into variables. All of this is off if `World.is_exact`.
- `return f()` and `f()` at the end are the same code, and so are `return *p = x` and `*p = x`. On ARM, so are
  `return a` and `return` for the first argument. Such a function only returns nothing if there are callers and none
  of them looks. Dropping a result is worse than showing one too many.
- Most queries only analyze a few functions, so that no known caller looks at a result proves nothing by itself.
  `lift/mentions` finds every call, jump and address of a function without analyzing the code around it, and
  `World.sees_callers` says whether all of them were analyzed. An address in code or data and an export count as a
  caller that nobody knows.
- What one caller passes says nothing about the others. A parameter only becomes a structure of the C library if all
  analyzed callers agree, and a `bool` if `World.sees_callers` holds and all pass 0 or 1. Calls to itself do not
  count.
- Objects on the stack only become variables of their own if nothing that gets their address reaches past the end.
  Whatever a callee, a loop or an unknown function may reach stays in one array.
- `roundtrip.py --readable` tests these guesses, one function at a time. Compare the failures with those of the last
  version. Expected ones: `minus_quotient` and `quotient_times`, because GCC turns `-(x / y)` into `x / -y`, which
  overflows for the smallest `x`, and on ARM64 functions that return their first argument, because they look as if
  they returned nothing (`gives_back`).

## Known gaps

- No model for AVX-512, SHA-512, most of MMX, shadow stacks, `lahf`, `rcl`/`rcr` by `cl`, `fptan`,
  `fsincos` and BCD.
- `_Complex long double` results (two x87 values), and structures by value with more than 16 bytes
  that callers copy with AVX (they print a note).
- ARM64: no model for SVE, SME, `fcmla`, products of matrices and dot products beyond v8.2, memory tags,
  `cpy`/`set`, and flags as a number (`mrs nzcv`). Assembly that jumps from one function into the
  middle of another (AES and SHA-3 in OpenSSL) comes out in pieces, with notes.
- Cortex-M: linked little-endian ARM ELF32 with M-profile attributes, integer Thumb/Thumb-2
  and single-precision VFP including hard-float parameters. Double precision, DSP extensions, ARM state, dynamic linking
  and `unit` rebuilding for this target are not supported. In stripped code, supply the
  function entry address if there is no symbol, unwind entry or direct call to it.
- Stripped x86-64 and ARM64 files without `.eh_frame`: about one in seven functions is not found. Nothing refers to
  most of those, and only a tail jump goes to others. On ARM64, some are next to a jump through a register, where they
  look like labels. Go's table of functions (`.gopclntab`) is not read. Parts that GCC moved away are not found, either:
  a jump there looks like a call of `g_2400()`.
- Some labels in hand-written assembly may still count as functions. In `libdav1d`, 19 starts are left that nothing
  explains yet, apart from a few that are called through a register.
- Cortex-M calls can miss arguments on the stack, without a note, in two cases. With `-Oz`, Clang moves code that
  stores them into functions of its own (`OUTLINED_FUNCTION_1`). And where the code also uses the address of
  that place, as to check how deep the stack is, the first of them can look like a local variable.
- `decompile` and `fragments` show local structure views for non-overlapping fields of
  different widths or types at fixed offsets. Offsets are in bytes. Ambiguous accesses,
  arrays and exact `unit` output keep ordinary pointer arithmetic.
- C++ exceptions: landing pads are not connected to the code that throws.
- Statically linked programs do not rebuild: calls of the functions that their startup code picks (`memcpy` and others
  with several versions) go through `.plt` entries that the unit does not define.
- Which of two "not a number" values an operation returns can differ, since C leaves it open.
- Large functions get notes about left-over registers that mean nothing.
- Large functions keep many `goto`s: where a store or call is shared by exits from nested loops or
  switches, removing the jump would need a copy of it or a flag.
