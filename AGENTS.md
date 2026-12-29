# Repository Guidelines

bloodcomp is written in [Blood](https://github.com/anomalyco/blood), a pre-alpha language with its own toolchain.
Don't guess syntax or library calls from other languages: `blood guide` prints the syntax and the core laws,
`blood guide std` the typed signatures of the standard library, and `blood guide list` all topics.

## Project Overview

bloodcomp disassembles linked programs and libraries and decompiles them to C. It reads ELF files for x86-64, i386, ARM64,
32-bit ARM (with Thumb) and MIPS32, PE files for all of these but MIPS32, and Mach-O files for x86-64 and ARM64.

There are three kinds of C output, with different rules (`lift.OutputMode`):

| Command | Mode | Purpose |
| --- | --- | --- |
| `decompile` | `Readable` | For reading. Uses DWARF and PDB, and may guess types and strings |
| `fragments` | `Fragments` | Single functions that each compile on their own. The readable analysis, but without debug information |
| `unit` | `Unit` | One C file that compiles and behaves like the original. `is_exact()` is true for this mode only |

**The output must never be silently wrong.** An instruction without a model prints as `UNMODELLED("...")`, which stops the
program when it gets there. What can't be traced prints as `UNDEFINED` or gets a `// Note:`. Prefer keeping a possible
argument or result to dropping it, but only if the ABI allows it. On i386, an extra register parameter can shift every
argument for callers outside the file (`lift/i386_registers.blood`).

## Architecture & Data Flow

`load`, `render` and `print_all` in `main.blood` run these stages:

| Stage | Entry point | Result |
| --- | --- | --- |
| Load the file | `elf.Image.parse`, also for PE and Mach-O | `elf.Image` |
| Find functions that nothing lists | `cfg.discover`, `cfg.discover_arm64`, `cfg.discover_mips`. For 32-bit ARM, `find_modes` does it while loading | More functions in the `Image` |
| Collect what is known | `lift.World.new` | `lift.World`, which all later stages use |
| Infer signatures, callees first | `World.learn_watched` (`lift/schedule.blood`), which lifts each function with `World.study` (`lift/learn.blood`) | Signatures in `World` |
| Lift for the output | `World.finish_all_watched`, then `take_finished` (`lift/learn.blood`) | `Lifted`, with an SSA graph (`ir.Func`), and its `abi.Signature` |
| Infer types across calls | `emit.prototypes` | `emit.Prototypes` |
| Plan and print one function | `emit.prepare`, then `emit.print` | `emit.Output` |
| Assemble a unit | `emit.unit` | C text |

- **Lifting:** `World.lift` builds the blocks with `cfg.build` and turns them into IR with `translate_with`
  (`lift/lift.blood`). That calls `Lifter.insn` for x86-64, else `i386_insn`, `arm64_insn`, `arm32_body` or `mips_block`.
- **Architectures** also branch in `load` and in `cfg/`. They share the code from `ir.Func` on, apart from checks of
  `machine` and of the calling convention (`abi.Convention`).
- **Signatures:** `World.own_signature` checks declarations (including debug information), then inference, then the library
  tables in `abi/`. Local definitions normally skip the library lookup. On System V x86-64 and AAPCS64, `World.new` gives
  linked binary128 helpers such as `__addtf3` their library declarations by name.
- **Crashes:** only whole-file `decompile`, `diagnostics`, `fragments`, `signatures`, `structs` and `unit` on files that
  can be read again qualify for supervision (`supervise.blood`). Named queries run directly. The supervisor retries to
  isolate a crash. If a worker finishes with functions left out, the command exits 3. If recovery fails, the worker's
  failure determines the exit status instead.
- **Cache:** `funcs` and most commands that name functions keep their answers on disk (`cache.blood`). The key covers the
  input and the executable, so a rebuild is enough to get new answers.
- **Layers:** `x86`, `arm64`, `arm32`, `abi` and `diagnostic` use no other layer, `ir` uses only `abi`, and `lift` never uses
  `emit`. This isn't written down elsewhere, but the code keeps to it. A few helpers in `cfg/` and `elf/` do call `lift`.

## Key Directories

| Path | What the name doesn't say |
| --- | --- |
| `x86/`, `arm64/`, `arm32/`, `mips/` | Decoders and printers. What an instruction computes is in `lift/`. i386 uses `x86/` |
| `elf/` | All file formats, and which parts of a 32-bit ARM file are ARM, Thumb or data (`modes.blood`) |
| `cfg/` | Basic blocks, and the search for functions in stripped files |
| `lift/` | Machine code to IR, and inference over the call graph. Files that start with `arm64`, `arm32`, `i386` or `mips` are for that architecture, but MIPS arguments are in `arm32_arguments.blood` |
| `emit/` | IR to C: control flow, variables, types, printing |
| `abi/` | Calling conventions. `library.blood` and `syscalls.blood` are generated |
| `tests/` | C fixtures for the round trip. Blood tests are next to the code, in `*_tests.blood` |
| `tools/`, `ci/` | Python checks that take a built binary, and what CI needs |

"Layout" in `SCRATCH.md` describes the parts of each directory.

## Development Commands

```sh
blood pkg fetch                        # once, in a new clone
blood check                            # types and ownership of all code
blood test lift/call_tests.blood       # one test file
blood test -k 'part of a test name'    # tests by name; exit status 2 if none matches
blood test                             # all Blood tests
blood build -o target/bloodcomp        # Git ignores /target/
```

To look at one function (`NAME` can be an address such as `0x401136`):

```sh
target/bloodcomp disasm FILE NAME
target/bloodcomp ir FILE NAME             # the SSA form
target/bloodcomp decompile FILE NAME      # or `fragments`, or `unit`
target/bloodcomp diagnostics FILE NAME    # reported problems as JSON Lines
```

- Run `blood check` as well as `blood test`, which only checks the code that its tests reach.
- `blood lint` exits 1 on `main` because of old warnings. Only new ones count:
  `python3 ci/regressions.py lint BASE_DIRECTORY` compares with another checkout.
- The scripts in `tools/` don't build anything. Build again before you run them.
- ELF object files are refused. Link a test input, for example with `gcc -shared -fPIC`.

## Code Conventions & Common Patterns

### Style

- Blood has no formatter yet, so match the code around you: four spaces, explicit `pub` or `priv`, `Owner.name` for methods.
- A directory is a namespace, and the files in the root are `bloodcomp`. A file has one topic, and code for one architecture
  has its name in front: `lift/arm64_vector.blood`, `Lifter.arm64_vector`.
- Most booleans start with `is_`, `has_` or `may_`, and limits with `MOST_` or `LONGEST_`.
- `///` comments say in plain sentences what something means or why it is so. Most files open with one.

### Patterns

- **Errors:** the edges of the program fail with small types (`Exit`, `elf.Unsupported`, `x86.Undecodable`, `pdb.Invalid`).
  Report uncertainty with a `diagnostic.Problem`. `diagnostics` prints one JSON line per problem. For C comments,
  `diagnostic.push_notes` skips problems with `has_note` set to false and prints each explanation once per function.
- **Dependencies:** services are effects. A function names them in `needs { ... }`, and `main` or a test supplies them with
  `provide { ... }`. The analysis itself needs none (`elf.Image.parse`, `World.lift`, `emit.print`).
- **State and concurrency:** functions that are ready at the same time are analyzed in parallel, all with the same `World`.
  `World.apply` then adds the results one by one. The output must not depend on the number of threads or on the order of a
  `Set`, so sort what you take from one.

### Rules that the analysis relies on

- Think of all three output modes. A guess that helps the reader belongs behind `!w.mode.is_exact()`.
- Build IR nodes with `Func.bin`, `Func.un` and their neighbours, which simplify and share them. Every rule in
  `ir/simplify.blood` has to be an exact identity on two's-complement values.
- Guesses never confirm each other. What `emit/` or `lift/aggregates_inference.blood` infers must not go back into lifting.
- Once `emit/` has planned the variables, build conditions and selects with `Func.fresh`. A shared node may already be a
  variable that is assigned later.
- An `ir.Memory` table is only right until a block, a statement or a node changes.
- Expressions are deep graphs. Visit each node once: read as trees, they grow exponentially.
- For ARM, the flags hold the opposite of ARM's carry, so that conditions mean the same as on x86.
- Fix the general cause. Never treat a file, a name or an address specially, and never remove a note, a parameter or a result
  without proof in the code.

### Where to make common changes

| Change | Where |
| --- | --- |
| x86 instruction | `x86/tables.blood`, `evex.blood` or `apx.blood`. Then `Lifter.integer`, `vector_part`, `newer`, `across`, `x87` or `special` in `lift/`. If it writes something that its operands don't show, also `x86/effects.blood` |
| ARM or MIPS instruction | `decode.blood`, `format*.blood` and `effects.blood` (not in `mips/`) of the architecture. Then the `Lifter.arm64_*`, `arm32_*` or `mips_*` method in `lift/` |
| Instruction that moves the stack pointer | Also `lift/frame.blood` or the `*_frame.blood` of the architecture |
| Operation that C lacks | Call `Lifter.call_helper` and add an `@name` block to `HELPERS` in `emit/unit.blood`. List dependencies in the header (`@name uses dep1 dep2`) and put their blocks first |
| Library prototype | The tables or the list of headers in `tools/prototypes.py`, which writes `abi/library.blood` |
| Simplification | `ir/simplify.blood` for identities, `ir/settle.blood` for phis, `ir/tidy.blood` for blocks |
| Printed C | `emit/expr.blood` (expressions), `print.blood` (statements), `tree.blood` (control flow), `plan.blood` (variables), `types.blood` |
| Flag or command | `Command`, `command_of` and `options` in `symbols.blood`; `USAGE`, `render` and the test for `is_whole` in `main.blood`. A flag that changes the output also belongs in the cache key (`answer_for` in `cache.blood`) |

### Commits and pull requests

- The subject is a plain sentence about the behavior, without a prefix such as `fix:` and without a period:
  `Keep displaced reads in the incoming ARM32 argument row`. The body explains the rule, its limits and what the tests cover.
- `main` only takes pull requests, once `checks` has passed on an up-to-date branch. They go in as merge commits. Recent
  branches are called `fix/<topic>`.

## Important Files

| File | Role |
| --- | --- |
| `SCRATCH.md` | Design decisions with their reasons ("Decisions") and what doesn't work yet ("Known gaps"). Search it before you change an area, and correct what your change makes wrong. Parts of it are out of date: the code and `checks.yml` win |
| `main.blood`, `symbols.blood` | Commands, and options with the loading of symbols |
| `lift/world.blood`, `lift/schedule.blood`, `lift/learn.blood` | What is known about the program, the order of the analysis, and inference |
| `emit/unit.blood` | Start of the C file, and the helpers in `HELPERS` |
| `.github/workflows/checks.yml` | Everything that a pull request has to pass |

`main_tests.blood` has over 400 KB, and several files in `lift/` and `emit/` have over 100 KB. Search them, or list the
signatures with `blood map --sig FILE`.

## Runtime/Tooling Preferences

- **Blood:** `package.blood` pins the version, now 0.0.25. `blood toolchain install VERSION` gets a missing one, and
  `blood build` needs Clang 16 or later. To change the version, run `blood toolchain use X.Y.Z` and `blood pkg update`, and
  update the archive and its checksum in `ci/Dockerfile`.
- **Packages:** the only dependency is `binfmt`, one of Blood's own packages. Look in `blood guide packages` before you write
  something that they already have.
- **Python 3:** the checks use the standard library, and `climb.py` and `check_types.py` also pyelftools.
- **Other architectures:** the round trips need cross compilers and QEMU's user mode. `ci/Dockerfile` lists the packages.
- **Generated files:** never edit `abi/library.blood` or `abi/syscalls.blood` by hand. `tools/prototypes.py` has no options:
  every run overwrites `abi/library.blood`, even one with `--help`.
- **Untrusted programs:** the DecBench kits for `tools/evalkit.py` contain malware, so never run their binaries.
  `tools/rebuild.py` runs what it rebuilds, so give it only programs that you trust.

## Testing & QA

Blood tests run on machine code that is written in the test, and never compile `tests/*.c`. The round trip does: it
decompiles each fixture, compiles the result, and compares both versions on random inputs.

```sh
# One function, in about a second
tools/roundtrip.py --only sum_up --builds 'gcc -O2' target/bloodcomp tests/loops.c
# All fixtures. Also with --arch arm64 or --arch arm32, and with --readable for `fragments` instead of `unit`
tools/roundtrip.py target/bloodcomp tests/*.c
tools/roundtrip.py --arch i386 target/bloodcomp tests/i386.c tests/fields.c tests/flags.c
# Big-endian MIPS32. Repeat with --arch mipsel for little-endian MIPS32.
tools/roundtrip.py --arch mips --builds 'gcc -O0,gcc -O2' target/bloodcomp tests/mips.c tests/complex.c
# Generated functions, and calls on Cortex-M
tools/roundtrip.py --random 50 --seed 1 target/bloodcomp
tools/thumb_calls.py --strict --count 50 --builds 'gcc -O1' 'gcc -O2' -- target/bloodcomp
# The helpers in `HELPERS`, and the tests of the scripts, with the version of Blood from package.blood
tools/check_helpers.py
BLOOD_TOOLCHAIN=0.0.25 python3 ci/test_regressions.py
```

### What a pull request has to pass

CI runs `blood check`, `blood test` and most of the checks above, and compares the result with the base of the pull request.
With a checkout of the base in `BASE_DIRECTORY`, these are the two main comparisons:

```sh
python3 ci/regressions.py base BASE_DIRECTORY /tmp/base    # compares lint findings, then builds the base
python3 tools/climb.py target/bloodcomp --base /tmp/base --jobs 6
```

- `climb.py` counts `fragments` as `clean` if they pass the signature and `goto` checks, admit no gap and have no `WRONG`
  verdict. Of these, `static_clean` counts functions whose behavior wasn't compared. Only `verified_clean` requires a
  match with the original.
- With `--base`, a new `WRONG`, a change from `same` to `partial`, a lost comparison or a newly dropped result fails the
  check. A drop in `clean` or `verified_clean` also fails it, except for functions that lost that status solely because
  of new `// Note:` comments. See `gates` in `tools/climb.py`.
- CI skips i386 if `/usr/lib32/crt1.o` is missing or the runner can't execute the 32-bit probe. It skips each MIPS byte
  order whose cross compiler is missing. Check for notices and run the affected round trips yourself after a change there.
- A fix needs a test that fails without it. There is no coverage requirement.
- Never change `tools/climb.py`, `tools/roundtrip.py` or a test to make a change pass.

### Reading the results

- `WRONG` is a bug: the output looks complete but behaves differently. `partial` means that the output admits a gap.
- `roundtrip.py` exits 0 even if it compared nothing, for example after a typo in `--only`. Look at the number of `same`.
- With one binary, `thumb_calls.py` only fails with `--strict`. `functions.py` and `compare_objdump.py` exit 0 despite
  mismatches.

### Adding tests

- **Blood tests** go into the `*_tests.blood` next to the code, or into `main_tests.blood` for whole commands. The name is a
  sentence that states the behavior, such as `test "a slot can come before the address that code chooses"`. The input is
  machine code as bytes, with its assembly in a comment, and assertions look for parts of the output.
  `emit/slots_tests.blood` has short examples.
- **Helpers:** `image_to_search` (`cfg/discover_tests.blood`), `bare_program` (`lift/endings_tests.blood`), and
  `shown_alone` and `texts_of` (`emit/plain_tests.blood`) are in the namespace `elf`. Test files elsewhere declare that
  namespace to use them. There are also `learned_for` (`lift/call_tests.blood`), `mips_image` (`lift/mips_tests.blood`) and
  `printed` (`main_tests.blood`).
- **C fixtures** go into `tests/*.c` if C can express the case. A line such as `//@ i32 sum_up i32* n` before a function gives
  its types, and the top of `tests/roundtrip.c` explains the format. Put functions for one architecture last, after
  `//@only ARCH`. This selects tests, not what the compiler sees. In a mixed file, also guard target-specific code
  with the matching preprocessor test, such as `#ifdef __x86_64__` for `//@only x86-64` in `tests/roundtrip.c`.
- **CI coverage:** x86-64, ARM64 and 32-bit ARM pick up `tests/*.c` automatically. The i386 step lists `tests/i386.c`,
  `tests/fields.c` and `tests/flags.c`; both MIPS byte orders use only `tests/mips.c`. Put new cases in a listed file
  or add the new file to the corresponding step in `.github/workflows/checks.yml`.
- **Known faults** have a line `//@lost` or `//@wrong`. Remove it together with the fault: a `//@lost` that is no longer true
  fails the round trip.
