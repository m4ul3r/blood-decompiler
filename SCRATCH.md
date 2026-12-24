# bloodcomp: working notes

A disassembler and decompiler for x86-64 ELF files, written in Blood. The question it answers: can
Blood carry such a tool? Yes. Whole programs, among them Python 3.12, git, Perl and Vim, were
decompiled to C, compiled again, and then did what the originals do.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood build -o /tmp/bloodcomp
/tmp/bloodcomp funcs FILE                  # also finds functions in stripped files
/tmp/bloodcomp disasm FILE [NAME...]       # NAME can be an address such as 0x4770
/tmp/bloodcomp decompile FILE [NAME...]    # for reading
/tmp/bloodcomp unit FILE [NAME...]         # one C file that compiles, with all data
/tmp/bloodcomp ir FILE NAME...             # the form in between, for debugging
```

## Layout

| Path | What it does |
| --- | --- |
| `x86/` | Opcode tables, instruction decoder, Intel-syntax printer |
| `arm32/` | A32 and T32: `decode` (classes, `it` blocks), `operands` (fields, the same for both sets), `effects` (`flow`, `written`), `format*` (objdump's syntax) |
| `elf/` | Segments, symbols, relocations, thread-local data, function bounds from `.eh_frame`; for 32-bit ARM, `modes` tells A32, T32 and data apart |
| `cfg/` | Basic blocks, tail calls, functions that never return; `discover` finds functions that nothing lists |
| `ir/` | SSA graph; `simplify` (identities only), `settle` (phis), `demand` (drops bits nothing needs), `divide` (division by constants), `flags`, `packed` (SSE lanes), `tidy` (blocks) |
| `abi/` | Calling convention, `printf` formats; `library` has 2,498 prototypes, written by `tools/prototypes.py` |
| `lift/` | Machine code to IR: stack (`frame`, `slots`), `call`, `variadic`, jump tables (`jumps`), `vector`, `x87`; `learn` infers signatures over the call graph, `world` keeps them |
| `emit/` | IR to C: control flow (`flow`, `tree`), variables (`plan`), `types`, `expr`, `data`, whole files (`unit`); `listing` prints the disassembly |
| `tests/` | C functions for the round trip: `roundtrip.c`, `programs.c`, `calls.c`, `extended.c` (x87) |
| `tools/` | The checks below |

## Checks

```sh
blood check && blood test                                     # rewrite rules on random expressions
tools/compare_objdump.py /tmp/bloodcomp FILE...               # disassembly against objdump
tools/compare_objdump.py --modes /tmp/bloodcomp FILE...       # finding A32, T32 and data without symbols
tools/roundtrip.py /tmp/bloodcomp tests/*.c                   # decompile, recompile, compare behavior
tools/roundtrip.py --random 150 --seed 1 /tmp/bloodcomp       # the same on generated functions
tools/rebuild.py /tmp/bloodcomp /usr/bin/xxd -o /tmp/xxd --run 'xxd /etc/hostname'
```

`roundtrip.py` tells "partial" (the output admits a gap) from "WRONG" (it looks complete and is
not). Only the second kind is a bug to chase. `rebuild.py` does this for a whole program or library:
it runs commands with the original and with the rebuilt file. New random seeds still find about one
bug in ten series of 1,500 checks, so that is the place to look for the next one.

## Decisions

- The output must never be silently wrong. What has no model prints as `UNMODELLED("...")`, which
  stops the program, and what cannot be traced as `UNDEFINED` or a `// Note:`. Arguments and results
  too many are harmless, missing ones are not.
- `decompile` is for reading and may guess that data is text. `unit` is exact: it keeps data byte for
  byte, in assembly, with labels, and leaves in `rax` what the original does.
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
- The x87 register stack is resolved while lifting, so `st(i)` is an ordinary variable. If a loop
  turns out to change the control word, the function is lifted again without that.
- Nodes that nothing needs become 0, so nothing may find them by their old content (`Func.forget`).
- Walks over expressions have to visit each node once. They are graphs, and grow exponentially when
  read as trees.

## Known gaps

- x86-64 ELF only. No model for `ymm`, AVX-512, SHA or shadow-stack instructions, `fptan`, `fsincos`
  and BCD. `wc -l` with AVX2 stops there, for example.
- Structures are not recovered: fields appear as `*(int32_t *)(p + 24)`. Names of variables are
  `v1`, `v2`.
- C++ exceptions: landing pads are not connected to the code that throws.
- Statically linked programs do not rebuild (`busybox`: `main` is not found).
- A second result in `xmm1` (`struct { double x, y; }`) is only noted, and so are thread-local
  variables of shared libraries.
- Large functions get notes about left-over registers that mean nothing.
