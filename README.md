# bloodcomp

A disassembler and decompiler for ELF, PE and Mach-O files, written in Blood.
`decompile` prints C for reading; `unit` emits a translation unit for recompilation.
For raw Motorola 68000 ROMs it also supports discovery, disassembly, SSA lifting, diagnostics and machine-state C.

## Build and try it

Install [Blood](https://github.com/anomalyco/blood) and a C compiler. The package pins the Blood toolchain in `package.blood`.

```sh
blood pkg fetch
blood build -o target/bloodcomp
cc -O2 tests/fixtures/simple.c -o target/simple
target/bloodcomp funcs target/simple
target/bloodcomp disasm target/simple sum_array
target/bloodcomp decompile target/simple sum_array
```

## Raw 68000 firmware

`--raw m68k` selects big-endian MC68000 code. For a flat dump use `--base ADDRESS`
(default zero). For separate ROM banks, specify each `--map FILE_OFFSET:ADDRESS:SIZE`
in decimal or hex. For example, the second half of this 256 KiB dump starts at `0x40000`:

```sh
set -- --map 0:0:0x20000 --map 0x20000:0x40000:0x20000 --vectors 0
target/bloodcomp --raw m68k "$@" funcs rom.bin
target/bloodcomp --raw m68k "$@" disasm rom.bin
target/bloodcomp --raw m68k "$@" ir rom.bin NAME
target/bloodcomp --raw m68k "$@" stack rom.bin
target/bloodcomp --raw m68k "$@" globals rom.bin
target/bloodcomp --raw m68k "$@" diagnostics rom.bin
target/bloodcomp --raw m68k "$@" decompile rom.bin NAME
target/bloodcomp --raw m68k "$@" unit rom.bin > target/rom.c
python3 tools/firmware.py target/bloodcomp rom.bin "$@" --capstone --metrics --json target/rom.json
```

`--vectors ADDRESS[:COUNT]` marks a table of 2–256 slots (default 256) as data.
The reset PC must point into mapped code. Other mapped handlers and repeated
`--entry ADDRESS` options add roots. With neither option, decoding starts at the lowest
mapping. `disasm` follows direct transfers, register targets and indexed tables.
Select a function by name or address. `# targets:` lists destinations established
on all recovered paths; `# possible:` marks an incomplete set. `# if register preserved:`
is a weaker hint, never a discovery edge or a solved call. Add `--json` for
one record per attempted instruction, including table slots in their original order.
When an earlier call prevents proof, `barriers` names that call site and the
register in question. The climb reports which known callees block the most sites.
`frame_guard` identifies the local pointer definition and the earlier calls
whose returning paths preserve it **if nonlocal stores miss live frame slots**.
This is evidence to check, not a calling convention. A byte stream also
requires enough stack and an intact sentinel. Neither `--stack` nor `--a5`
asserts that arbitrary pointers cannot alias a save. These guards never
change the score, the lifted register state or the actual C transfer.
`selector_origins` traces the source of a state word to individual callers'
A5 displacements. The address of a word does not prove its value is in range.
`selector_writes` lists possible writes to those cells, including other
24-bit bus mirrors. `transitions` lists writes through the selector register
in each recovered case (zero-based slot). A null value is not known, and
neither list is a complete inventory of all possible writers.
`stack_exclusions` gives the fixed writes that would need to miss the live
stack for a target to follow. These calls are still counted as unresolved.
`sweep` instead scans linearly, including unreachable bytes that might be data.

`globals` prints JSON Lines. Its header lists constant assignments to A5,
including temporary code pointers. Each `reference` gives the instruction,
function, access kind, byte count and signed displacement from the incoming A5.
`via` can be another address register copied within the block. A size of zero
means the code takes an address. An indexed access keeps its index register and
width; it has no single address. The final `global` rows group exact starting
addresses, not guessed objects, and count proved and assumed references separately.
Use `globals rom.bin NAME` to limit the references and counts to a function.

`--a5 ADDRESS` supplies a data base at otherwise unbound uses. It does not
replace a known value, a local clobber or conflicting assignments. Without it,
unknown addresses stay null. In C, `global_...` and `assumed_global_...` name
address calculations, not the contents of memory. Both use the runtime register.

None of these commands executes the ROM.

`stack` prints JSON Lines. The first record gives the initial supervisor SP, reset PC,
explicit SP loads and any supplied bounds. Each function reports its local downward
A7 displacement, including pushed return addresses. A nonempty `blocked` list
means the depth is partial. `normal_return.depth` includes nested calls on verified
return paths. `exception_frames` adds the hardware frame for each handler:
14 bytes for bus/address errors, 6 for other exceptions. None of these depths
bounds all interrupt nesting. Select functions by name or address to limit the
function and guarded-call records.
`preserves` lists the address registers verified unchanged on normal return.
`if_frame_intact` lists any additional preserved registers and conditional
pop. `save_slots` gives each verified four-byte save relative to the entry
SP, the saving instruction and its matching reloads. `stream: true` marks
a variable byte stack. A verified quotient bound can also give a conditional
`depth` and `stream_output.max_bytes`, including the terminator. In
`separated_buffers`, half-open `output` and `stack` spans are relative to
SP immediately **before** the call; `stack` includes the pushed return PC.
When a wrapper relies on a nested save, follow `save_dependencies` to
the callee. Its `entry_offset` is measured from the wrapper's entry SP.
Add it to the callee's slot offset to locate the protected bytes.

For a recognized fixed-decimal conversion, `fixed_decimal` shows the
candidate A6 scratch window, padding loops and the counted copy. The
initial precision clamp is not a limit on the exponent or integer digits.
`if_scratch_intact` applies only if the source and final cursor are ordered
inside that window, the control slots and return PCs stay intact, and the
prefix is absent or a single sign. The copy includes one extra byte; the
sign is emitted separately. The inclusive padding limit reserves a leading
carry byte, the point and the final byte. `next_wide_slot` is a neighboring
direct reference, not proof of the caller's buffer size. These bounds do
not by themselves prove that normalization fits or resolve a call.

`fixed_decimal.thresholds` lists signed comparisons used to pad a digit
chunk. The terminating zero only bounds nonnegative chunks. If a later
mapped read reaches `INT32_MIN`, `signed_max_bytes` gives a separate
bound for all signed values. That read can be outside the decimal table,
even in code. A null bound means the analysis found no such stop.

For a counted fill, `if_chunks_intact` links the remaining count to an
earlier signed frame slot. Let `n` be that slot, replacing negative
values with `fallback`; a separate constant path also uses `fallback`.
With width `w` and `k` chunks the padding is
`max(n - n % w - (k - 1) * w, 0)` bytes. This assumes calls return with
the live counters and frame base intact and that no other write changes
the iteration slot. It gives neither an exponent bound nor a guarantee
that the destination fits.

If the board's stack allocation is known, pass `--stack LOW:HIGH` to bloodcomp or
`tools/firmware.py`. This declares that **all live stack bytes** lie in that interval,
including LOW but excluding HIGH. The endpoints must be even, the interval at least
four bytes, and the stack must not alias mapped ROM on the 24-bit bus. `stack_resolved`
marks calls justified by fixed-write exclusions or by `stack_replay`. The ordinary
resolution score remains independent of the declaration. A conditional floor computed
from the reset SP is a requirement to check, not an observed RAM boundary.

`stack_replay` follows the caller from `entry` to that particular call.
It tracks stack bytes and mapped constants through nested calls, checks
return PCs and explores both arms of an unknown branch. Its `depth` is
the peak below the caller's entry SP **before** the requested call.
For each earlier outer call, `depth` includes the pushed PC and nested
frames; `outputs` lists half-open ranges written in the caller. Both
use SP just before the earlier call as zero. The proof applies only at
the listed site. It is not a calling convention or a whole-stack bound.
`nested` lists register calls whose actual operands were checked inside
an earlier invocation. The result does not carry over to other callers
of the same routine.
If replay stops, `frame_guard.replay_stop` identifies the instruction,
active call chain and reason. A stopped proof is not a witnessed overwrite.
An offset such as `entry SP+4` names the slot supplying a pointer, not
the pointed-to object. If `--byte` excludes the goal, `without_bytes`
retains the earlier blocker on the path without those assumptions.
For a moving zero-byte search, every possible starting cursor needs a
terminator at its own stride. A confirmed zero bounds the scan but does
not rule out earlier matches.

`replay_stop.need` describes a missing fact on the stopped path:

- `padding`: `first` and `last` are inclusive cursor offsets from the
  replay entry SP. `room` is the number of consecutive bytes available
  before a protected stack slot for **every** such cursor.
  For a recognized reduction, `if_chunks_intact.max_selected` gives the
  largest nonnegative input whose remaining padding fits that room. It
  does not account for later stores or guarantee that the input is small.
  For an increment-to-zero fill, `negative` gives the signed interval
  established on this path. The final increment writes nothing, so
  `min_for_room` is `-room - 1`. If the code reloads the same count after
  the loop, `reread.min_to_preserve` also keeps the fill short of that
  slot. Neither limit is a bound on the actual exponent.
- `record`: `first` is the first undecided physical probe address.
  `last_disjoint_skip` gives the largest number of strides that keeps the
  reported store's entire range inside A5 RAM and outside ROM and stack.
  Null means even the first store fails this check. This is not a record
  count, a known terminator or a bound for other writes.
- `argument`: `slot` supplies a pointer; `offset` and `width` describe
  the store through it. `sp` is the current SP relative to the replay entry.

`if_first_exit` reports a fresh replay in which undecided arrivals at
that one loop exit immediately. A known count is not shortened.
`if_argument_disjoint` asks instead what would still fail if writes
through that one incoming pointer missed the live stack, ROM and sampled
inputs. Other RAM values are forgotten. `offsets` encloses the writes
seen before the new stop, relative to the argument value, with an
exclusive upper endpoint. It is **not** a buffer size. Neither experiment
supplies a target, return effect or score. A different stop has a `pc`,
`reason`, `calls` and, when available, its own `need`. If the experiment
finishes, `reached` lists the call sites visited and `steps` counts the
work shared by those sites. This is not evidence that the premise holds.
An absent experiment gives no conclusion.

`checked` inside an experiment lists up to 32 local bounds inspected
before it stopped. `copy_bytes` counts the remaining bytes at a DBF
test, not any store before the first test. `word_index` gives the byte
index in Dn.W for a word store, not the address of that store. Both
endpoints are inclusive. The ranges cover only the checks already made;
they do not certify every path through the instruction.

`profile_return` rows in `stack` show which invocations gained a return
effect under the declared profile. Their `depth`, like `normal_return.depth`,
starts **after** the return PC is pushed. Proving a call's target does not
by itself prove how the callee returns.
When a replay justifies that return, `replay_site` points to the guarded
call whose proof crossed it. Otherwise `return_replay` lists a separate
check through the return, including any extra writes made by the callee.

`a5_guard` lists additional conditions on a call: each relative write names
the earlier call whose incoming A5 it uses. `a5_resolved` requires a known
or explicitly supplied base at each such site and `--stack` disjoint from
**all** listed relative and fixed writes. For guards marked `ram: true`,
`--a5` also asserts that the indicated cells are ordinary, coherent, writable
RAM, with no intervening device, interrupt, DMA or other external changes.
Their base must be even and their physical bytes must not overlap ROM.
The climb separates calls resolved by stack bounds alone from those requiring
the A5 profile. Neither changes the strict score or the code discovered.

`ram_replay` follows stores and reloads across calls under the same
coherent-RAM condition. It requires `--stack` and an even `--a5`. The
`writes` list covers physical bytes within signed 16-bit reach of A5.
Except for identified status cells these must be ordinary RAM. `fixed`
lists additional writes outside that window; they never supply a later
value. Both lists must miss ROM and the stack, including 24-bit mirrors.
At a join, only values that agree on all returns survive. `visits` counts
checks of the goal on the explored paths, not observed executions.
When several loop arms reuse a single loaded pointer, `joint` lists its
definition and the number of checks per call. This is one proof from
the entry, not a cycle of calls assuming one another's targets.
Without a byte assumption, `ram_resolved` counts only in the A5 profile.

`stack` lists `poll` records for a non-updating memory `TST` immediately
followed by `BEQ` or `BNE` back to that test. `zero` describes the final
sample **if the loop exits**. A write to a status byte, even through a
mirror, never determines its next value. The `polls` in a replay or a
stopped proof identify the loops it crossed. This assumes no interference
with other tracked storage, not that an interrupt arrives or a device
responds. Generated C performs every read and can stop on its budget.

If an external specification constrains a RAM word, use
`--word ADDRESS:MAX:STRIDE` on either command line. For example,
`--word 0x8000:4:1` declares values from zero to four inclusive;
`--word 0x8010:24:2` declares only the even offsets from zero to 24.
Repeat for separate words. Use even guest addresses, `MAX` at most 32767
and divisible by `STRIDE` (1 or 2). Mirrored duplicates and aliases of ROM
or the declared stack are rejected. These are assumptions about each
16-bit read, **not** values inferred from initialization.
RAM replay can use a zero maximum at a matching `TST.W` through A5
or an absolute address. `word_reads` records those checks. Both physical
bytes must stay disjoint from the writes, including through mirrors.
Word-only replays count at the `--word` tier, not at the A5 tier.

An indexed call needs bounds covering every selector source under `--a5`.
For a counted loop the analysis must still check the induction, each
possible write and the stack exclusions. `word_guard` records the reads
and writes; only `word_resolved` counts in the additional
`resolved_indirect_calls_under_words` total. No earlier score includes it.

For a mode byte known from outside the ROM, `--byte ADDRESS:VALUE`
declares the value (0–255) of each 8-bit read. For example, `--byte 0x8011:0`
is **not** a claim about a 16-bit read at `0x8010`. Do not infer it from
startup code. Repeat for distinct physical bytes, avoiding ROM, stack,
and both lanes of every declared word. RAM replay can use these values
at `TST.B` through A5 or an absolute address. It records the test PCs
in `reads` and rejects writes to a sampled byte. `byte_resolved` is
counted only in `resolved_indirect_calls_under_bytes`, which includes
any supplied word profile. Neither flag changes the actual bus accesses.

For `ir`, replace `NAME` with a function from `funcs` or one of its instruction
addresses. The graph shows register and flag values, big-endian memory accesses,
calls, computed jumps and the return PC. Call inputs are machine state, not an
inferred source signature. `diagnostics` prints JSON Lines for gaps such as an
unresolved transfer or unknown stack adjustment. It accepts function names too.

`decompile` prints C11 functions with an explicit `struct m68k_state`, not guessed
source prototypes. Local loops and conditional arms appear in execution order;
the `resume` switch at the end handles re-entry after a transfer or budget stop.
`fragments` adds entry markers and requires exact starts for numeric selectors.
Neither mode has link-time dependencies on other routines.
`unit` adds `m68k_run(&state, until_pc, budget)` for the selected code (all by default).
Set `pc`, registers and status yourself. Supply `read` and `write` callbacks that access
the guest bus through `user`, converting 1, 2 or 4 big-endian bytes to or from a number.
The unit contains no ROM data; reads of constants and tables use these callbacks too.

Execution stops **before** the block at `until_pc`, for example a return address
placed at `a[7]`. The budget counts lifted blocks. The result distinguishes completion,
budget exhaustion, unmapped code, missing hooks, STOP, exceptions, unmodelled operations
and use of an undefined value. `undefined_ccr` marks unspecified XNZVC bits. Calls and
returns use the guest stack rather than host recursion. The unit does not model a board,
interrupt delivery, bus faults or self-modifying code.

Leave `state.observe` null for normal execution. An optional read-only
observer receives the instruction PC, address, value and a reference value.
`M68K_SAVED` / `M68K_RELOADED` identify the address register by number;
match them by guest slot and invocation, not just by register. Selector
events report the last even slot offset, word events the declared maximum,
and guarded call events the candidate target and the guest return-PC slot.
`M68K_BAD_SELECTOR`, `M68K_BAD_WORD` and `M68K_OTHER_TARGET` report
disagreements without clamping the value, rereading memory or changing
the transfer. The observer must not mutate guest state or the bus.
A selector read can produce both a selector event and a word event:
an in-table offset can still violate a narrower declared input bound.
`M68K_BYTE` and `M68K_BAD_BYTE` compare a sampled byte with its declared
value. They retain the logical address, even on a physical mirror.
`M68K_THRESHOLD` and `M68K_NEGATIVE_CHUNK` report the table base,
raw chunk bits and nonnegative padding limit at the comparison. A negative
chunk defeats that particular limit; it does not prove an overrun.
`M68K_PADDING` reports a fill's current cursor, raw counter before the
update and remaining byte stores, including modular counts for a zero
input to a decrement-until-zero loop. `M68K_RECORD` reports the probe
address, actual byte read and stride. Neither event predicts future input.
At a recognized decimal copy, `M68K_COPY_WINDOW` or `M68K_BAD_COPY_WINDOW`
reports the computed source, full count before word truncation, and scratch
capacity. This does not check destination storage or change the copy.

To watch for intervening writes, supply zero-initialized tracking state
and storage for the maximum number of simultaneous saved slots:

```c
struct m68k_slot slots[32];
struct m68k_watch watch = {.slots = slots, .capacity = 32};
state.watch = &watch;
```

Keep both alive across transfers and budget stops. `watch.overlap` stays
set after any generated write touching a tracked slot, including one
that puts the original bytes back through a bus mirror. `watch.lost` means
storage ran out or a save and reload could not be paired. `watch.count`
counts open slots. The observer receives `M68K_SLOT_OVERLAP` with the
writer PC, address and value; the reference packs the write width in bits
31–28, An in 27–24 and the slot's bus address in 23–0. `M68K_WATCH_LOST`
reports the first gap. Only marked saves and generated writes are visible;
absence of a report does not prove noninterference.

For the [firmware climb](SCRATCH.md#the-firmware-climb), add `--base OLD_TOOL` to compare
builds. `--capstone` needs the Python `capstone` package; omit it for a standard-library-only report.

For an independent reference, install PyGhidra 3 and set `GHIDRA_INSTALL_DIR`.
Add `--ghidra target/rom-ghidra.json` to the firmware command above. It creates
a fresh Ghidra analysis on first use and reuses it only for the same bytes,
mappings and roots. The report separates Ghidra's independently discovered code
from per-address SLEIGH decoding. The closest bundled classic language is MC68020,
so a decoder disagreement needs review rather than an automatic override.

To compare the lifted integer results and condition codes with both the Ghidra
P-code emulator and `qemu-m68k -cpu m68000`, run:

```sh
python3 tools/compare/m68k_semantics.py target/bloodcomp --json target/m68k-semantics.json
python3 tools/compare/m68k_c.py target/bloodcomp --mode all --all
python3 tools/compare/m68k_c.py target/bloodcomp --mode all --all --stack-profile
python3 tools/compare/m68k_c.py target/bloodcomp --mode all --all --stack-profile --a5-profile
python3 tools/compare/m68k_c.py target/bloodcomp --mode all --all --stack-profile --a5-profile --word-profile
python3 tools/compare/m68k_c.py target/bloodcomp --mode all --all --stack-profile --a5-profile --word-profile --byte-profile
```

The first command runs generated register operations, lists Ghidra differences separately
and fails on a disagreement between bloodcomp and the MC68000 execution reference. The
second compiles all three C modes and compares runtime inputs, ordered memory
accesses, calls, branches and resumed loops with QEMU. The profile runs include
a relocated data base that overwrites a saved pointer, changing the actual call.
Neither executes a firmware image.

## Source map

This is one Blood package rooted at `src/`. Start at [main.blood](src/main.blood) for the CLI.

- [image/](src/image/) loads binaries. [debug/](src/debug/) reads DWARF and PDB information.
- [arch/](src/arch/) decodes instructions. [cfg/](src/cfg/) finds functions and basic blocks.
- [lift/](src/lift/) translates instructions into [IR](src/ir/) and infers calling conventions using [abi/](src/abi/).
- [emit/](src/emit/) turns IR into C expressions, statements and translation units.
- [project/](src/project/) manages saved projects, queries and edits.

## Tests

Run `blood check` and `blood test` for the full package. Unit tests sit beside the code in `*_tests.blood` files.

`blood test src/main.blood` alone can miss [CLI integration tests](src/integration/) that exercise the CLI through test helpers. To include them in a targeted run, use:

```sh
blood test src/main.blood src/integration/
```

[Native fixtures](tests/fixtures/) are inputs to the [round-trip runner](tools/roundtrip.py), which compiles and executes both the original and the decompiled code. Use only trusted fixtures.

See the [working notes](SCRATCH.md) for saved projects, the [detailed layout](SCRATCH.md#layout) and [additional checks](SCRATCH.md#checks).
