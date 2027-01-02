# bloodcomp: working notes

A disassembler and decompiler for ELF, PE and Mach-O files, written in Blood. The original
round-trip targets are x86-64 and ARM64 ELF. Whole programs, among them Python 3.12, git, Perl, OpenSSL
and Vim, were decompiled to C, compiled again, and then did what the originals do. For ARM64, that
goes for 42 of 45 programs of Ubuntu 24.04, with a few commands each, and for 44 of 59 of Debian 12.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch                              # once, in a new clone
blood build -o target/bloodcomp
target/bloodcomp import FILE -o FILE.bcdb   # make a new, self-contained project
target/bloodcomp funcs FILE                  # also finds functions in stripped files
target/bloodcomp disasm FILE [NAME...]       # NAME can be an address
target/bloodcomp modes FILE                  # ARM, Thumb and data ranges
target/bloodcomp signatures FILE [NAME...]   # DWARF, PDB or inferred prototypes
target/bloodcomp decompile FILE --pdb PATH [NAME...]  # use a matching local Windows PDB
target/bloodcomp structs FILE [NAME...]      # record definitions and field offsets
target/bloodcomp decompile FILE [NAME...]    # for reading, including named fields
target/bloodcomp diagnostics FILE [NAME...]  # one JSON object per issue, no C output
target/bloodcomp fragments FILE [NAME...]    # individual C definitions and entry addresses
target/bloodcomp unit FILE [NAME...]         # C translation unit, without debug-type guesses
target/bloodcomp ir FILE NAME...             # the form in between, for debugging
```

`package.blood` names the version of Blood. If it is missing, `blood toolchain install VERSION` gets it. An installed Blood can
refuse a checkout that names an older version, as 0.0.29 does. `BLOOD_TOOLCHAIN=VERSION` builds an earlier commit all the same.

Blood keeps a database of 1 to 2 GB for each checkout in `~/.cache/blood` and does not delete it with the checkout.
`BLOOD_CACHE_DIR` moves all of them, and `BLOOD_DB` one of them; both have to be outside of the checkout.

## Saved projects

`import` and `add` accept the same linked images as `decompile`. A project contains the entire input (including
unmapped bytes), and for PE, the matching PDB if used at import. Use `--no-pdb` to exclude it or `--pdb PATH` to
select one. Queries against a project don't search for sidecars; the same flags can disable or override its stored
symbols for one query. Treat a project and the cache as private copies of the input. `import` and `export` publish
a completed file by hard link in the destination directory. They require hard-link support and won't overwrite
another file. Edit a project through one path, not a symlink or hard-link alias: the rollback journal lives
beside that path. Only move a closed project, not a database with a live or interrupted transaction. If a
commit reports an uncertain outcome, reopen and check `history` or `images` before retrying, especially undo.
Project readers can run together. A writer waits for them and excludes other writers. A command waits up to
30 seconds for project access; it does not retry a transaction. If an edit changed the state while another
command was analyzing it, that command refuses to publish its result. Retry it against the new state.

```sh
bc=target/bloodcomp
$bc import program -o study.bcdb --image original
$bc add study.bcdb program2 --image other
$bc images study.bcdb
$bc funcs study.bcdb --image other
$bc analyze study.bcdb
$bc status study.bcdb
$bc search study.bcdb parse
$bc issues study.bcdb unresolved_jump
$bc callers study.bcdb main
$bc callees study.bcdb main
$bc refs-from study.bcdb main
$bc callpath study.bcdb main process
$bc xrefs study.bcdb 0x401000
$bc cfg study.bcdb main
$bc why study.bcdb main
$bc dependencies study.bcdb main
$bc query study.bcdb why main cfg main xrefs 0x401000
```

Without `--image NAME` or `--image NUMBER`, a query or edit uses image 1. Image numbers start at 1, and names
default to the input basename. Each image has its own history. Compare two projects with `diff LEFT RIGHT`: it
pairs images by name and compares the original inputs, PDBs and current decisions, not revision numbers.

`analyze` builds a whole-image readable index; the other graph commands build it on demand. `cfg` gives
inclusive ranges of decoded bytes, blocks, exits and typed edges. `cfg`, `why` and `dependencies` accept an
entry or an address in one decoded range, including a cold part. Shared code needs an explicit entry.
`callers` and `xrefs` use the requested address itself. `callers` includes resolved calls and tail
transfers, not guesses about indirect targets. `xrefs` also covers branches, addresses and data accesses;
`block-read` and `block-write` identify a block when no exact instruction site was established. A missing
reference is not proof there are no uses. `why` separates the displayed declaration from physical ABI evidence,
including caller observations, competing debug declarations, register effects and diagnostics. Its answers
can differ from a named query with fewer witnesses. `dependencies` includes data and other inputs to inference
as well as direct calls. `reanalyze` forces a fresh index without removing edits. `--no-cache` uses memory only
for the index. An isolated worker failure returns status 3 and does not publish a partial generation.

`callees` and `refs-from` look in the other direction, from a function to the targets of its calls or all its
references. They accept an entry or an address in one decoded range. `callpath PROJECT FROM TO` follows known
calls and tail transfers from such a function to the exact target. It shows one shortest path with call sites,
including a zero-hop path to the same entry. It never walks a guessed edge. No known path does not rule out
an indirect call.

`search` looks for a literal substring in indexed names, active renames, comments, tags, bookmarks, signatures,
variables and types. It ignores ASCII case and distinguishes current and former names. `issues` lists all indexed
diagnostics, including those that do not count as incomplete. Filter by `unresolved_jump`, `stack`, `arguments`,
`unsupported_instruction`, `ambiguous_result` or `incomplete_analysis`. Both commands quote text as JSON strings.

`query` takes pairs of command and target: `why`, `cfg`, `dependencies`, `callers`, `callees`, `xrefs` or
`refs-from`. It opens the project once and reads a single generation. Each pair gives one JSON line with `image`,
`revision`, `command`, `target`, the resolved `address` as hex, and `output` exactly as for that individual command.
Order, repeated requests and empty answers are preserved. An invalid pair fails the whole request without partial output.

`status` reads the selected image and checks the saved index without building or repairing it. It reports `missing`,
`current`, `stale`, `damaged`, `unavailable` or, with `--no-cache`, `disabled`. A valid index shows the generation,
revision, completeness and how many function rows were rewritten. It also shows how many studies were reused
or computed across all rounds and how many bodies needed new type inputs. The surveys and reports reused in groups
are part of the study count, not extra work. If it restored the previous analysis instead, it says so.
`not saved` appears after the computed studies only if some could not be saved, because the next run would
not read from their bytes what this one went on with. Those are computed again in every run. The results
are right, but it is a fault: report it.
`cached IR` counts reused study reports whose function bodies were left packed: the code, and whatever else
the brief of a function does not have. `opened` counts bodies unpacked for subsequent use. Temporary reads
by parallel tasks are counted separately and can include the same body more than once. `retired packed`
counts final bodies skipped at printing, not intermediate reports that a later round replaced.
`study packs` counts the packs selected for the current loader assumptions, before inspecting their contents.
`study decompression` counts successful control and payload inflations and the bytes they produced, not
compressed file sizes. Logical bytes count the studies in accepted packs before compression. Repeated
private graph reads can inflate the same bytes more than once. Uncompressed members need no inflation.
`row checks` counts functions checked together and individual proof pages fetched when a group could not
be reused. The same page can be requested in two print batches. `body-only inputs` counts individual
observations proved by body identity and their direct arguments without replaying a table log.
`pointer votes` counts what functions with unchanged inputs showed about pointers before: the votes that
a solver had to read again, and those that stayed packed. What a call passes is always read and is in neither.
`propagation` counts components reused and computed, not functions or time saved. A pointer component
has transfers and evidence for a number, access extent or pointer. A record component includes all
candidate relations, even rejected ones, or an independent declaration or caller-witnessed object.
Width components count nontrivial seeded forwarding groups. A whole answer reused without further
work credits its saved components; direct local facts and unsplit fallbacks are not separate hits.
`directed` counts work inside changed components, not additional whole hits. For pointers it counts
families (a port and its fields, or the stack of a function). A visit includes a supporting source
needed again. For records it counts non-self relations when a certain fit survived. For widths it
counts outgoing lists skipped or scanned, including repeat visits. A solve without a usable inner
proof gets no credit in this line.
`propagation inputs` counts transfer producers, record contributors and width owners whose
contributions were covered by a matching proof or needed inspection. The local reads that authorize
a contribution still have to match. An owner can contribute to several passes.
`propagation reads` counts the saved solution pages opened or skipped during forward analysis.
`propagation pages` counts those kept, written or removed. Both report stored payload lengths, not
filesystem traffic or total index size. Restoring a previous analysis uses neither path.
`reports` counts accepted findings, including retries. Even an unchanged caller contract can supply
new local evidence. The last four counts are surveys, bodies, reverse edges and caller contributions
that did not need replacing or registering again.
An annotation or checkpoint can advance the revision without making the index stale.

Examples of edits (use addresses and types appropriate to the selected image):

```sh
$bc checkpoint study.bcdb before
$bc rename study.bcdb 0x401000 process
$bc type study.bcdb Request 'struct Request { int flags; const char *data; };'
$bc signature study.bcdb process 'int process(struct Request *req, size_t n)'
$bc variable study.bcdb process arg:1 'size_t length'
$bc variable study.bcdb process sp:-12 'int remaining'
$bc comment study.bcdb process 'Check the length first'
$bc tag study.bcdb process reviewed
$bc bookmark study.bcdb 0x401008 dispatch
$bc boundary study.bcdb 0x401000 32
$bc patch study.bcdb 0x401008 9090
$bc clear study.bcdb variable process arg:1
$bc edits study.bcdb
$bc history study.bcdb
$bc undo study.bcdb
$bc redo study.bcdb
$bc restore study.bcdb before
$bc export study.bcdb --clean -o share.bcdb
$bc compact study.bcdb
```

An edit is one transaction. `BLOODCOMP_AUTHOR` (default `USER` or `local`) labels it, not an authenticated
identity. `clear PROJECT KIND TARGET [KEY]` removes an edit. Comments, tags and bookmarks each have one value
per address. Names must be C identifiers. The printed local name can gain a suffix to keep a global or callee
visible. `boundary` sets the inclusive start and byte length, without crossing another function or cutting a
decoded instruction. `patch` takes pairs of hex digits at a mapped VA or `file:OFFSET`; offsets in the history are
file offsets. Patches cannot overlap or remap the image. They change what every mode reads, not the original
chunks. `unit` and `fragments` ignore analyst type, naming and boundary assumptions; a renamed selector still
resolves to the original entry. An unmatched local or parameter is reported rather than rebound by SSA number.

`signature` uses the selected function's name and native calling convention. It accepts up to 32 scalar or
pointer parameters with optional names, and `(void)` for none. `type` accepts a named struct or a typedef,
including fixed-length fields and nested records. Use the target ABI's sizes and alignment. Variadic and
function-pointer declarations and unsupported ABI projections are rejected. `arg:0` is the first argument;
`sp:-N` is a byte offset below the entry stack pointer. Use one line per value.

Undo and redo are recorded, not database rollbacks. A new edit abandons redo, but not a named checkpoint.
`changes PROJECT FROM [TO]` shows the net decisions added, changed or removed between named checkpoints, or
from `FROM` to the current state. It does not restore anything. No differences produce no output.
Restoring a checkpoint is itself undoable. `compact` reclaims SQLite space without deleting history. A clean
export rebuilds all images and active edits at revision zero. It drops old edits, authors and checkpoints,
**not** input bytes, embedded debug information or current annotations.

`apply PROJECT FILE` reads a nonempty JSON array of edits as one transaction. Each row is an array of strings:
an edit command followed by its literal arguments, without the project path or options. For example:

```json
[
    ["rename", "main", "entry_point"],
    ["comment", "entry_point", "Check the input length"],
    ["tag", "entry_point", "reviewed"],
    ["clear", "bookmark", "0x401000"]
]
```

Use the same edit commands as above, including `clear`, but not history or project commands. Select the image
once on the `apply` command. Names and clears see earlier edits in the file; use addresses to disambiguate names
when exchanging them. Patches are relative to the starting image. The final set must be valid together. The last
value for a slot wins. An error commits nothing, a net no-op makes no revision, and one `undo` reverses a batch.

The portable SQLite file has application ID `BCDB`, schema version 2. `project`, `image_info`, `regions`,
`modes`, `parts` and `chunks` describe the images, mappings and original bytes. Addresses use 16 unsigned
hex digits. `edits` is the active set; `revisions` and `edit_changes` hold history. Version 1 opens as a
single `main` image and upgrades on the first committed write. Other versions are refused.

## Disposable caches

`funcs` and named `decompile`, `fragments`, `signatures`, `structs`, `disasm` and `ir` queries reuse a disk cache
when `/proc/self/exe` is available. It keeps the x86-64 and ARM64 discovery scan per
image, and answers per command and ordered list of names: asking for a caller as well can change a
callee's signature, because then all that the caller leads to counts, too. Changing the input bytes or rebuilding the tool invalidates those
entries. Whole-file exports and `unit` bypass the answer cache, as do raw PE queries that look for a PDB.
Project keys also distinguish the image, saved debug source and relevant edits. A single `ir` selector in a
project can reuse a bounded binary SSA snapshot, not a rendered dump. It reconstructs flow, memory and text
on demand. Small leaves, oversized graphs and multi-selector IR queries are lifted normally.
Project refreshes can also reuse the scan for possible callers in a checked cache slot. A patch, different function bounds
or a change to which entries have debug parameter checks needs another scan. Losing the slot only costs time.
Separate `.index` databases hold one generation of the graphs, references, evidence and diagnostics of a whole image, from the
readable analysis. Unlike a project, this is a private, versioned format: one table, because each small one would leave most of a
page empty. Most rows are all that is said about one topic and 4 KiB of addresses, by the function that says it
(`src/project/groups.blood`), and compressed if that saves space. No rendered function body is stored.
The first row has a checksum of every other one, and each row is compared with that when it is read. So nothing old, missing or
foreign can pass for the truth, and nothing has to wait for the disk: after a power cut, the file can be any mixture of old,
new and empty pages, and what is wrong with it is noticed as soon as something needs it. Then the index is deleted and made again.
The index has the names of the file, and a query adds the ones that somebody chose. In all commands, a name means what somebody
calls that, else what still has the name in the file, else what had it there before somebody chose another one. A stub for something
that the image itself exports does not count, and commands that print a function only look at functions. A name that only the
debug information has works in queries, but not in edits, which do not read that.
When the analysis inputs return to their previous state, as on undo or redo, the index can switch back without
running inference. It checks the saved pages and restores only what changed. It keeps one such change, with
a budget for old pages of four times the input size, at least 128 KiB and at most 2 MiB. If they don't fit,
none are kept. A different mapping or other global assumption rules out this shortcut. The project's own
journal and its checkpoints have no such limit.

Which roots start, who calls whom, who waits for whom and the order that follows are worked out in every run, from
what is known before the first analysis and from the surveys, and never kept. A check of what a kept value was made
from, a hash over calls or over what a decision looked up, says that its inputs are the same, not that it is the
value which they give: an index that named a caller which does not exist, or that let no root start, changed the
answers without a sign. Only working the value out shows that, and for each of these that costs a run about what
carrying, reading and checking it costs. So the index keeps no result that a run can derive from what it has in hand
anyway. What it keeps is the result of work: studies, the proofs for groups of them, type inputs, answers and rows.
The scheduler looks at what the roots call outside of themselves before anybody waits: a new split part can change
its callers without moving the call.
Each wave sees a single snapshot, even when the results are applied one by one. Changing when a function
ran does not change what another function reads from its finished body. Maps record the lookups a task
makes, including missing entries (`src/watch/`).
Where many tasks look at a large value, each is told its hash, which the map keeps until the value changes
(`watch.Map.for_large`): signatures, surveys, kept registers and debug records.
A task's lookups are one run of bytes (`watch.Log`): every list of owners once, as ascending numbers, and after
the lists one short number for each look that says which list it means and how many fields it skips. The
index stores exactly these bytes, so unpacking a list is one copy and one pass over its form, a check builds
nothing from it, and a group of studies copies its list back as it came. Only bytes that are a list as
`watch` writes one unpack at all (`sound`), so no reader checks its form again.
A list can be sound and still not be about this image: it names a page or a symbol that the image does not have. The
image gives such an owner no answer and counts it (`Image.strays`). A run that has counted one keeps nothing of what
it made, and the index is removed and built again, as for a row that does not read. A list that the run made itself
never names such an owner. The image only counts after it was told that lists may be saved
(`Image.expect_saved_lists`), which a run with an index does before it reads one. Until then such an owner stops the
program.
What the image says about a page of the file and about a function is the same for a whole run. It is packed once,
when the watching starts (`Image.prepare`), and a check copies it. So nothing may change the bytes or a function of
the image between that and the last check; what renames a function for the output puts the name back first. A run
in which a function came or went in between stops. One that changed where it is would go unnoticed, as a changed
byte of the file always did.
The index stores each result with its lookups and a hash of their answers. It can reuse that result whenever
those answers match, whether after another edit, in another round of inference, or on
undo. Results still take effect in order. An unchanged survey or an already registered edge need not be
published twice. Neither a matching contract nor an identical body excuses checking new caller demands,
imports or invalidations from earlier in the wave. An old result never counts as something known.
The directory lets a run skip packs for a different mapping or debug source. It is not evidence for a
hit: each selected pack must still match the program and the loader. A group can replay its combined
read list without unpacking the individual lists. A changed input sends it back to those lists.
The index checks a pack's complete contents before trusting its directory. Looking up a job or a group
in that directory needs no decompression. Jobs in the same wave share a control stream once any of
them needs it. It contains contracts and individual lookups but not the function graphs. Older answers
can stay compressed when a newer one fits. Graphs and final lifts have independent frames. Keeping
an answer through compaction does not require decompressing its frame.
In a wave, unchanged groups can skip the individual jobs. A group names the exact studies from checked
packs, in order. All the lookups of its members must still match in this wave. A mismatch, a lost read
log or a removed pack sends the work back to individual checks. The optional scheduling data is bounded
by a quarter of the study budget for one run.
On a long chain of invalidations it keeps track of which callees still hold a caller back. A new call can
change that order. The final pass checks every selected function on entry and after learning new callees;
between rounds it rechecks unresolved functions and looks for changes to the contracts the others used.
A checked study can supply its contract without reconstructing its SSA graph, and without unpacking most
of what the analysis found. Each finished function has a brief: the fields that others ask about without
looking at its code. They are the first bytes of the saved value, so nothing else of it is read. The rest
stays packed, and so do the jumps of the function, until a pass opens the body or the function is lifted
again. The same full-body fingerprint applies either way. A study is saved only if its bytes read back as
what the run goes on with and start with the brief; otherwise the next run studies the function again.
When a task needs a callee's graph or another field it can read it privately; between waves a pass can
open just the bodies it needs. Even a body left packed is removed at its original
place in the print batch, so later lookups see the same callees as in a fresh analysis.
Each function's index rows likewise keep a record of the lookups made while describing and printing it.
Small windows of neighboring functions also have a joint check. The check includes the ordered entry
addresses, edits, caller evidence, lookups before printing and lookups during printing. A successful
check leaves the individual proof pages on disk. An order-sensitive print still needs its own proof.
Within a failed window the index checks each row, rather than printing every neighbor again.
The type pass saves each body's own observations, including strings, tables and the uses of call results,
with the body and the other inputs it read. It first checks the whole answer. Even a changed forwarding
edge need not invalidate a worklist that never used it. Otherwise the current transfers decide which
parts of the graph can be checked separately. Fields stay with their bases and displaced words of one
stack stay together. The order of conflicting evidence matters: removing a number can change the order
in which pointers from a different group are considered. Caller agreement is always checked again.
So a body's votes are saved in two parts. Only what callers pass is read every time. The rest stays packed
while the whole answer holds, and comes back in the order in which the body showed it once a solver runs.
Inside a large group, compare incoming transfers and the votes left after removing numbers. A lost
edge changes its former recipient. Follow changes to their consumers, then replay their current
sources too: a pointer can reach a result before a later structure vote shuts off that path. A
sibling that can send nothing into this worklist can keep its answer.
Record components include possible joins and the owners of fields, not just the joins that succeeded.
Adding or losing a bridge invalidates the enclosing proof on both sides. Certain joins and their cuts
can survive a change to tentative or field relations, never the reverse. The current declarations,
layout numbering and assignment order apply even to reused layouts. Caller evidence is formatted
only for descriptions that have to be made again.
The index keeps observations about calls, memory effects, return bits and frame arguments under the
complete body identity. Record accesses, argument masks and stack reach have additional read logs:
new information about a different function can change them. Argument widths can reuse independent
connected groups. Changes to a group, including lost callers and split cycles, start from today's local
masks, never the last answer. With the same ordered members, an unaffected source can replay its
successful deliveries between fresh visits. The three optional solutions each get at most the image
size before framing, bounded between 128 KiB and 4 MiB. When space is tight, keep the enclosing
proof first. Missing solutions cost a solve, not another lift.
A change to one body need not rebuild the evidence for all the others. Consecutive producers with
the same ordered transfers keep their pointer delivery lists. A removed producer still counts against
its old recipients. An unchanged sequence of record or width observations can skip joining the
observations again. Allocation sizes, declarations and parameter exclusions still apply to the result.
Each solution starts with its checked answer. On a miss, the solver can ask for the component
history bound to that answer. Large pointer delivery lists have their own slots, so even then a
matching range of producers can keep its pages without opening them. A changed range needs the
old recipients as well as the new ones. An untouched range inherits its manifest checksums; a
page that was read needs an exact byte match to survive. Short insertions can move a page boundary
without forcing a rewrite of the tail. Unused slots and surplus pages go away in the same transaction
that publishes the new answers. `status` and restoration check every saved row. A damaged skipped
page can survive a forward edit until a check or an edit that needs it.
Demands on fixed text storage have their own proof, because they also depend on the current readers after those
observations have been combined. A retained caller can need new text demands even when its own bytes are unchanged.
A patch runs discovery on the patched image. The analysis watches the file pages it reads, including reads outside
the function, and the names, extents and callers it looks up. A boundary or a name with special meaning, such as
`main`, can change the list of functions or how they are called without discarding independent analyses. An edit
that changes a shared assumption, such as the loader's memory map or the calling convention, still needs a full pass.
A run keeps the results of its largest functions, which take the most time for each stored byte: up to 16 times the size of
the image before compression, but at least 2 MiB and at most 64 MiB. All runs together get about twice that. Then those packs go
which nobody has needed for the longest time. If one run needs something from too many, new packs take over just that. Damaged
ones are made again. `reanalyze` starts without any studies and rows.
Queries share a lock beside the index, and whoever changes it has that alone. If the index cannot be used at all, the answer comes
from memory.
A generation records the last rewrite of a row, not the last check. Annotations are displayed without rerunning analysis. Do not depend on these
files for persistence: deleting the entire cache must only cost time.
Use `bloodcomp --no-cache COMMAND FILE ...` to skip reads and writes, or set
`BLOODCOMP_CACHE_DIR` to an absolute directory (default `$XDG_CACHE_HOME` or `~/.cache`).
The private `bloodcomp/` subdirectory can contain decompiled text. It is safe to remove.

`diagnostics` uses the same analysis as `decompile`. Each line gives `function`, `entry`, `address`,
`category` and `detail`. Addresses are hexadecimal strings. Use `category` rather than parsing the
explanation. An empty listing means there were no reported problems, not proof of equivalence.

A fragment query with both matched and unmatched addresses still prints the matched functions.
Its answer is not cached, so each invocation reports every missing address. `ir` requires a selector.
Uncached `decompile` output is written in batches. A unit or a set of fragments needs its shared
declarations before the first definition can be written.

The reader accepts linked ELF on x86-64, i386, ARM64, ARM32 (ARM and Thumb) and MIPS32
(both byte orders), PE32/PE32+ and Mach-O, including supported slices of universal files.
Linked Mach-O kernel extensions can be opened separately. A kernel collection (`MH_FILESET`)
opens as one address space with the sections and names of its members. Use addresses when
several members define the same name. Extensions that still need relocation are refused.
ELF files need no section headers (`src/image/elf/outline`).
Use `signatures` and `structs` with a function name to see what was recovered for that
function. `structs` without a name also lists unreferenced source records. Fixed accesses
at compatible offsets can establish an inferred prefix, not a complete size or original
member names. `gap_` bytes are unknown. Indexed arrays, places in a row of one width and
conflicting accesses are not evidence of a record. These are reading aids, not a promise of recompilation on new targets.

On PE files, `funcs`, `disasm`, `signatures`, `structs`, `ir` and `decompile` look for
the CodeView file name and then `IMAGE.pdb` alongside `IMAGE.exe` or `IMAGE.dll`. The
build machine's directories are ignored. The GUID and the age of the DBI stream must match. A bad automatic
match warns and falls back to normal analysis; an explicit `--pdb PATH` fails instead.
`--no-pdb` disables the search. No symbol server or Windows installation is needed.
A parameter gets a name from the PDB only if its register or its type shows which one it is: Microsoft's compiler lists
those that nothing uses last. Otherwise it keeps its number. Clang lists them in the order of the source, so there the
position is enough.

The reader follows unchanged pointers across direct calls and returns. Compatible field
observations can therefore give a wrapper and its callees one shared record. Passing the
address of a member, indexing an array or finding overlapping scalar widths is not enough.
When a pool advances its cursor by the requested size and returns the previous position,
each allocation can have its own layout. A large request no longer supplies fields to a
smaller one. A fixed-size constructor can still share a record with its readers.
On ARM32, a logical parameter can span core registers and the stack or several VFP lanes;
large structure results can use a hidden destination. Stripped projections are guesses.
For Cortex-M code that switches to an external stack and restores the saved
core registers, `cortex_m_sp`, `cortex_m_lr` and `cortex_m_r` show the guest
register state. These writes do not change the C program's native stack.
Stack expressions without sufficient evidence still carry a diagnostic.

## Layout

| Path | What it does |
| --- | --- |
| `src/main.blood`, `src/integration/` | CLI entry point and command-level tests. `src/main_tests.blood` covers option handling and output delivery |
| `src/arch/x86/` | Opcode maps as text (`tables`, with AMD's FMA4, XOP and 3DNow!; `evex` for AVX-512; `apx`), decoder, Intel-syntax printer, and what instructions change apart from their operands (`effects`) |
| `src/arch/arm64/` | ARM64 decoder, printer, and which registers an instruction reads and writes |
| `src/arch/arm32/`, `src/arch/mips/` | ARM/Thumb and MIPS32 instruction decoders and printers |
| `src/arch/m68k/`, `src/cfg/m68k.blood` | MC68000 decoder, printer and recursive discovery from ROM entry points |
| `src/image/` | Shared image model and address lookups (`image`); `elf/`, `pe/` and `macho/` read linked formats. `raw/` maps headerless ROM banks |
| `src/debug/dwarf/` | Source prototypes and layouts from embedded debug info |
| `src/debug/pdb/` | Native MSF 7, procedure and public symbols, CodeView types and field lists |
| `src/cfg/` | Basic blocks, tail calls, functions that never return; `discover` finds functions that nothing lists |
| `src/ir/` | SSA graph; `simplify` (identities only), `settle` (phis), `demand` (drops bits nothing needs), `divide` (division by constants), `flags`, `packed` (SSE lanes), `tidy` (blocks), `switches` (tests that were a `switch`), `labels` (its cases), `memory`, `alias` and `clobber` (which writes each load can see) |
| `src/watch/` | Maps and sets that can say which entries a task has looked up, for the index of a project. Everything that inference learns is in one |
| `src/abi/` | Calling convention, `printf` formats, system calls (`tools/syscalls.py` writes them); `library` has 2,495 prototypes and what their pointers point to, with others for 32-bit ARM and i386 (`tools/prototypes.py`) |
| `src/lift/` | Machine code to IR: build each function (`lift`, `ssa`), track stack slots (`slots`), recognize code without optimization (`plain`), and keep whole-program facts (`world`) |
| `src/lift/jumps/` | Jump tables (`jumps`, `many_tables`), calls into a function’s own middle (`inside`) and jump threading (`thread`) |
| `src/lift/calls/` | Arguments and results at call sites (`call`), variable arguments (`variadic`), calls into saved contexts (`resumed`) and declared prototypes (`declarations`) |
| `src/lift/inference/` | Infer signatures over the call graph (`learn`), results (`trails`, `endings`, `results`), effects and forwarding calls (`passing`) |
| `src/lift/schedule/` | Schedule analysis across threads and reuse cached studies |
| `src/lift/x86/`, `src/lift/i386/` | x86 integer, vector (`vector`, `across`, `newer`), x87 and system instructions; 32-bit register arguments, frames and stack cleanup |
| `src/lift/arm32/` | ARM and Thumb lifting, call arguments, division helpers, context switches and return recognition |
| `src/lift/arm64/` | ARM64 integers and memory (`arm64`), `float`, `vector`, `crypto`, `atomic` (also system calls), `call`, `frame` |
| `src/lift/mips/` | MIPS32 delay slots (`mips`), `integer`, `memory` (also `lwl` with `lwr`), `float` (coprocessor 1), `frame`. O32 argument handling shares `src/lift/arm32/arguments` (`Taken.leads`) |
| `src/lift/m68k/` | Raw MC68000 blocks and register SSA, memory addressing, status, calls, integer and shift operations |
| `src/emit/m68k/` | C11 for raw MC68000 machine state, ordered memory hooks and guest control flow |
| `src/driver/` | Command parsing, selectors and worker supervision. A failed worker leaves out the function that stopped it on the next attempt (`World.failed`, exit status 3). `BLOODCOMP_FAIL=NAME:HOW` has a function fail on purpose (`trap`, `recursion`, `memory` or `print`) |
| `src/project/` | `session` opens a linked file or saved project for a command. `database` stores immutable inputs; `edits` and `history` keep analyst decisions. `cache` and the whole-image `index` are disposable. Both the index and the renderer use `src/emit/batch.blood` to print functions |
| `src/emit/` | Print functions (`print`, `batch`) and disassembly (`listing`) |
| `src/emit/statements/`, `src/emit/expressions/` | Recover control flow (`flow`, `loops`, `tree`, `tails`, `threads`, `depth`) and write values as C expressions (`expr`) |
| `src/emit/variables/` | Decide which variables to introduce and where to assign them (`plan`, `locals`, `objects`) |
| `src/emit/types/` | Infer types across calls (`prototypes`, `arguments`), recover structures (`records`, `alike`, `propagate`, `connect`), pass structures by value (`aggregates`) and recognize strings (`texts`) |
| `src/emit/unit/` | Data and tables (`data`, `tables`, `far`), single functions (`fragments`) and whole files (`unit`) |
| `tests/fixtures/` | C functions for the round trip. `loops.c`, `locals.c` and `readable.c` are for `--readable`, `results.c` has callers that the decompiler does not get to see, `returned.c` functions that return a number which came through a pointer, `stackargs.c` what calls pass on the stack, `by_value.c` structures that a function goes through, `far_tables.c` tables whose first index is far from 0, `system.c` system calls and threads' variables, `threads.c` atomics and spinning, `gotos.c` code that a compiler keeps once and jumps to, `complex.c` complex results with callers that the decompiler does not get to see, `noreturn.c` functions of the program that are called `err` or `error`, `passing.c` functions that only jump to another library, `x87.c` what calls and returns leave on the x87 register stack, `arm64_*.c` what only ARM64 has, `vectors.c` whole vector registers as arguments and results on x86-64, `i386.c` tables of addresses and divisions of two words, with types that also suit 32 bits |
| `tools/` | The checks below |

## Checks

```sh
blood check && blood test && blood lint
tools/compare_objdump.py target/bloodcomp FILE...               # disassembly against objdump
tools/functions.py target/bloodcomp PROGRAM...                  # strips programs with symbols, counts functions found, missed and made up
tools/roundtrip.py target/bloodcomp tests/fixtures/*.c                   # decompile, recompile, compare behavior
tools/roundtrip.py --readable target/bloodcomp tests/fixtures/*.c        # the same for `fragments`, also with --arch arm64
tools/roundtrip.py --readable --rebuild clang target/bloodcomp tests/fixtures/*.c   # shows text whose order C leaves open, where GCC happens to be right
tools/roundtrip.py --random 150 --seed 1 target/bloodcomp       # the same on generated functions
tools/roundtrip.py --interfaces 200 --seed 1 target/bloodcomp   # functions that hand each other small structures
tools/instructions.py > i.c && tools/roundtrip.py --partial target/bloodcomp i.c   # every vector instruction (--integer: the others)
tools/instructions.py --integer --undefined > i.c && tools/roundtrip.py target/bloodcomp i.c   # also the flags that the manual leaves undefined: none may be WRONG
tools/libm.py target/bloodcomp                                  # the math library, bit by bit
tools/rebuild.py target/bloodcomp /usr/bin/xxd -o /tmp/xxd --run 'xxd /etc/hostname'
tools/check_helpers.py                                        # each helper compiles without the others
tools/check_types.py OLD NEW [PROGRAM...]                     # types against debug information: fails if numbers become pointers
```

For ARM32 hard-float tests use `gcc-arm-linux-gnueabihf` and `qemu-arm`.
The differential runner executes only your trusted source fixtures and their
rebuilt versions, comparing return bits and buffer contents. In the `//@` descriptions, use `long` and
`ulong` for a `long`, which has 32 bits here, and types of a fixed width for the rest. The usual builds are
Thumb and ARM code from GCC and Clang. The text is compiled for the instruction set of the original, because
the lowest bit of a function's address depends on that.

```sh
tools/roundtrip.py --arch arm32 target/bloodcomp tests/fixtures/*.c
```

For i386, with `gcc-multilib`:

```sh
tools/roundtrip.py --arch i386 target/bloodcomp tests/fixtures/i386.c tests/fixtures/fields.c tests/fixtures/flags.c
```

For MIPS32 with O32 and hard float, in either byte order, with `gcc-mips-linux-gnu`, `gcc-mipsel-linux-gnu` and
`qemu-mips`, `qemu-mipsel`. No other check runs these, so do it after any change to `src/arch/mips/` or `src/lift/mips/`:

```sh
tools/roundtrip.py --arch mips --builds 'gcc -O0,gcc -O2' target/bloodcomp tests/fixtures/mips.c tests/fixtures/complex.c     # also --arch mipsel
```

For ARM64, these need `gcc-aarch64-linux-gnu`, Clang and `qemu-aarch64`:

```sh
tools/roundtrip.py --arch arm64 target/bloodcomp tests/fixtures/*.c      # also with --random
tools/arm64_instructions.py > i.c && tools/roundtrip.py --arch arm64 --builds 'gcc -O1' target/bloodcomp i.c   # --vectors: NEON
tools/rebuild.py target/bloodcomp ROOT/usr/bin/xxd -o /tmp/xxd --root ROOT --run 'xxd /etc/hostname'   # ROOT has the libraries
```

Pull requests run on GitHub-hosted Ubuntu machines (`.github/workflows/checks.yml`). The tested merge
and its first parent build in parallel with tests and lint. A push to `main` caches the next base binary.
Only the exact commit and CI image can reuse a binary; Blood can reuse compiler objects across revisions.
The jobs use the same image from GHCR. A branch in this repository publishes it on the first run after
`ci/Dockerfile` changes. Forks can use an existing image but cannot publish one.

`roundtrip.py` tells "partial" (the output admits a gap) from "WRONG" (it looks complete and is
not). Only the second kind is a bug to chase. A gap excuses nothing in the functions that are called: if the
function is right with the original ones, it counts as WRONG. Functions that could not be compared are left out,
with their names. `--seed` stands for other generated functions and for other inputs of all functions. `--builds`
takes other compilers and options, for example `'gcc -O3 -march=znver3'`. `tools/libm.py` found nine errors that no other check showed.
Four failures are expected there: `jnl`, `scalbl`, `dsqrtl` and `fsqrtl` use x87 in ways that have no model. They have to stop, not to give another number.
It calls the functions that take a `_Complex long double` through a small C program, since Python cannot.

A function whose text returns nothing, or only a part, is WRONG even if the result is still in its register: every
rebuilt function overwrites the registers for results at its end, and then loads what its own type says
(`tools/forget_registers.c`). A result of 64 bits that shows as an `int32_t` has to be right in
the register, and also as a caller in C gets it, with the sign in the upper half. A line `//@lost NAME ARCH BUILDS` in a test source names a function that is known to lose its
result in the builds that match. That is no failure as long as everything else is right, and it becomes one as soon as the
result is there, so that the line goes away with the fault. `--readable` counts such a function as WRONG. A structure that comes back in
memory is not covered: what the original wrote there can still be on the stack.

What these do not cover: `--random` makes functions of integers and one array, without calls, floating point,
structures, `while` or an early `return`. Two buffers can be equal but never overlap, and a count `n` is 24 at most.
What the decompiler prints is only compiled with `gcc -O1`. `tests/fixtures/builtins.c` has the copies and comparisons that
compilers write out in place of a call, since all originals are built with `-fno-builtin`.

For the arguments of calls on Cortex-M, with `arm-none-eabi-gcc`, Clang and `qemu-arm`:

```sh
tools/thumb_calls.py target/bloodcomp --verbose                 # generated functions: count arguments, run both versions
tools/thumb_calls.py OLD NEW --seed 2 --callers               # fails if a function got worse. Also with --plain
tools/thumb_calls.py --strict --builds 'gcc -O2' -- TOOL       # fails if any function is not right, as in GitHub's checks
```

## The firmware climb

`tools/firmware.py` measures static discovery and decoding, separately from the C round trip.
Use [the same mappings and roots](README.md#raw-68000-firmware) for both builds. The harness
takes `--base-address` for a flat ROM because `--base` names an earlier build of bloodcomp.

```sh
python3 tools/firmware.py target/bloodcomp rom.bin --base-address 0x8000 --entry 0x8100 \
    --base target/old --capstone --metrics --json target/firmware.json
```

With `--capstone`, climb `agreement_bytes`: the bytes of reached instructions whose length
and mnemonic agree with the reference decoder. This does not check operands or behavior.
Without a reference, `decoded_bytes` measures reach alone. In both cases, the denominator
is all mapped bytes, including data and padding; 100% is not the goal. A reviewed, complete
list of function starts (`--functions FILE`, one address per line, `#` comments) adds precision
and recall without using those addresses to guide discovery.

Work from the largest group of unresolved transfers or disagreements. With `--base`, loss
of a decoded instruction, function entry, destination, table slot or resolved transfer fails
even if totals improve. Exit 1 means a regression or no decoded code, 2 an unusable run.
The JSON records the ROM digest, layout, entries, indirect transfers and example PCs. The
ROM is never run.

Raw `funcs` sizes cover the initial contiguous run only. `disasm` includes detached branch
targets and assigns shared tails to the nearest root in control-flow edges, breaking ties
by address. Unknown opcodes, unresolved jumps and mapping boundaries stop a path.
Register values are traced through incoming paths and across calls only where the callee
preserves the register. A new incoming path can invalidate a previous conclusion. A
matched save and reload with a possible intervening overwrite can only suggest an
already known callee. It cannot make new code reachable or count as resolved.
A register that is never written can survive even without a known stack adjustment.
The caller can sometimes prove a saved register survives: substitute the actual
pointer arguments on every path and check all writes against the stacked PC
and the callee's save area. A frame-relative argument can meet this test; a
different address register by itself cannot. `barriers` lists earlier calls
that stop a strict trace. Report counts are per affected site and register,
not proof that a called routine actually overwrites the register.
When a matched restore is uncertain only because of writes to fixed addresses,
the listing gives a sufficient condition as `stack_exclusions` (address and
byte count). The target must follow on a fresh trace under just that condition.
It does not seed code or change the stack model, and it is not counted as resolved.
The `stack` query separates the vector SP and explicit assignments from the
observed minimum A7 relative to each function. A normal-return summary accounts
for nested frames, whereas the local measurement counts only the outgoing
return PC. Neither includes the incoming PC. The absolute analysis loses a fact
at disagreeing arrivals, stack bank changes or calls with unknown pops; a new
explicit A7 assignment can establish it again. If every arrival places the
callee's saved registers away from its fixed writes, that particular crossing
can be proved without any board assumption.
When an indirect jump uses the untouched stacked PC after releasing the
frame, it is a return for that entry only. Keep the register expression and
do not pop again. The listing still counts the machine jump, not a made-up
destination. Handler-local depths exclude the hardware frame. A fault and a
regular exception sharing an address are reported with separate frame sizes.

`--stack LOW:HIGH` is a separate contract for all active stacks. Account for
24-bit bus aliases even when the 32-bit guest addresses differ. Keep conditional
answers out of `complete`, the graph and comparison gates; use `stack_resolved`
and `resolved_indirect_calls_under_stack` for the supplied interval. In the IR
these facts may justify a call summary under the stated contract; the C always
computes the guest PC. The base binary and Ghidra never receive the contract.

`globals` reports constant A5 loads separately from the base reaching each
use. A5 can hold a code continuation before it holds a data pointer. Meet
callers, incoming branches, external roots and returning register effects;
never turn the most frequent assignment into a default. A displacement or
straight-line copy identifies a relative reference even when the absolute
address is unknown. An index is a variable term, not an exact address.
`--a5 ADDRESS` supplies an otherwise unbound data base at marked uses. It
cannot override a conflicting definition. For opaque calls only a write on
a path to a return contradicts the assumption about the continuation; a
reset loop alone neither proves nor disproves it. C names assumed addresses
separately, evaluates the actual register and retains bus reads and writes.

An A5-relative store may hit a spill. A proved base and a proved A7 can
separate them for a particular call. Otherwise `a5_guard` lists relative
byte intervals per crossing, along with any fixed writes. Specializing an
index needs the actual caller's arguments, including the right big-endian
lanes. A zero-terminated copy from a mapped literal can bound a fixed
output span, including when two branches pass different literals. A missing
terminator or a ROM alias rules that out. Following a pointer just stored
to an A5 cell requires an intact longword and a separate `ram` condition:
explicit even `--a5`, coherent data RAM, no asynchronous changes, no ROM
aliases. A prior guarded call's target and its preservation conditions
travel separately. A fresh trace
must reach the same singleton; none of this information goes back into
discovery. `resolved_indirect_calls_under_profile` includes the declared
base, whereas `resolved_indirect_calls_under_stack` excludes assumptions
about A5. Both are separate from the unconditional count.

At a join, preserve only facts true on every incoming path. Interleaved calls in a
loop must each have an independent local definition and meet every crossed call's
preservation obligations. `conditional: true` is a weaker hint for a saved, locally
defined pointer crossing a call without a preservation summary. It never supplies
evidence for the next discovery round. The comparison reports these hints separately.
Raw queries do not use the linked-image cache or saved projects.

When a computed jump chooses one of several continuations, trace the
destination and the equality required by the earlier edge on the same
paths. Use only complete selector edges. A tail into a closed region has
no normal exit only if every successor is present, including the return
site of every call. An SP assignment does not establish that property.

`preserves` in `stack` lists address registers unchanged on normal returns.
The independent frame pass checks the save, any nested calls, the exact
reload, and the return on each path assuming that nonlocal writes cannot
overwrite live frame slots. `if_frame_intact` is not a return summary for
lifting. A zero-terminated byte stack must push only nonzero bytes above
the sentinel and drain exactly through it. Keep different push counts
apart while bounding the quotient after each division. Count a bitwise
division as a full quotient only after 32 rounds with an initially zero
remainder. Losing a numeric bound need not lose the conditional pop;
never report a saturated iteration count as a depth. Compare the entire
output, including sign and terminator, with the callee's stack window.
`frame_guard` records the local load
and earlier crossings needed by the call. Joint loop proofs require a
definition for every member; conditional callee summaries may use only
previously established targets. Neither these guards nor the observed
`selector_origins` of a mutable table index make a target exhaustive.
Only a bounded frame with no conditional edges or unknown stores can
be discharged by a finite write check. Prove any output pointers land
in the caller's allocated frame on every path, and retain the remaining
absolute and A5 writes as exclusions. Any resulting return summary belongs
to that invocation alone, never to the callee in general.
Register locations in `save_slots` require the original saving instruction
to reach matching reloads on every returning path. Equality of values at
a join does not imply a common save site. The optional C observation hook
uses the address and value of the original bus operation, never a new load.

An alternative to a generic write summary is to replay an individual
caller's paths to a register transfer under `--stack`. Start at one entry
with arbitrary registers and no saved values. Track the same entry-relative
A7 through nested calls. Exact mapped loads can supply bytes of a literal;
other nonstack reads are unknown. Forget released bytes, reject writes to
live register pushes and return PCs, and require the matching return address
at the original stack position. An unknown caller store invalidates the
stack facts. An unknown callee store ends the proof. Do not prune an
unknown branch, count an unverified earlier call, or report a truncated
loop as a bound. The resulting `stack_replay` does not supply a general
callee return mask. Each outer call on a successfully checked prefix
can use its own verified pop and the intersection of all returning paths.
Test the last invocation separately: failing to verify its return must
not lose its independently proved target. A stop describes the limit of
this proof only.
For an earlier call on a failed path, replay a fresh prefix through its
own return. Never publish facts straight from a partially explored path.
Keep the supporting proof with a qualified return, including RAM accesses
that are unnecessary to establish the target but necessary for its effects.
An invocation can discharge a nested JSR through a register when its
actual operand is known at every visit and agrees with the sole candidate.
Keep these nested checks with the outer proof. Neither that site nor the
callee in general acquires a return effect from this use.

If stack-only replay stops, a separate pass can use coherent RAM under
the explicit A5 and stack contracts. Require the base to agree at the
fresh entry and never rebind a clobbered A5. Follow absolute and relative
accesses by physical byte, including bus wrap. Start with no RAM facts.
Union all output ranges but intersect returned bytes, registers and flags
before the next outer call. A bounded mask must cover every submask.
For a loop-carried call, compute the actual target at each visit and
verify the return before continuing. The call cannot justify itself.
Unknown stores and exhausted bounds stop the proof. A side-effect-free
status test with a sole EQ/NE back edge has one possible exit condition.
Check the state there without assuming that the exit ever occurs. Never
forward any byte of a polled cell, including aliases through other widths.
Fixed outputs outside the data window can be excluded from the stack but
cannot supply inputs. Reuse register-only arithmetic summaries without
guessing numeric results or the CCR. These are facts about normal returns,
not a model of interrupt delivery.
Close small counter loops only when rechecking every possible back edge
stops weakening the head. Union all writes and intersect returning facts
even when the trip count is unknown. Leave moving stores to instruction
replay. For a bounded digit stream, check the actual destination against
live saves, stacked PCs and the reread pointer, and retain every possible
length rather than assuming a typical number of digits.
After a zero-extended byte, a shifted or scaled word can bound a
nonnegative index. Charge the whole span unless a constant multiplication
or counted walk establishes a progression. In that case check every
possible write, not any gaps between records. Reject word wrap or an
unknown long index, and invalidate every overlapping
RAM fact, including pointers starting before that span. These bounds
do not establish actual index values or the size of a declared object.

Account for pending alternatives within the current invocation; a
suspended caller cannot consume the callee's branch allowance. The
shared instruction limit and maximum call depth still apply. Keep known
scan prefixes exact. For a strided probe with a range of possible starts,
each starting address needs a zero on its own progression. Include all
earlier undecided hits. The 16-bit iteration count can wrap independently
of the cursor. A contiguous RAM write interval is not one fact per byte.
An independently counted walk can have one more exit: the post-loop
comparison rejects the one-past cursor. Require the same counter, signed
word limit and stride on the back edge. A limit from one search says
nothing about another search over the same bytes.

At a repeated call sequence that increments a local counter, recheck
the body after every loss of facts at the loop head. An already covered
back edge is not a return. Keep the pending exit paths and still require
an actual normal return before applying effects to a caller.

For an unresolved moving store report the local separation requirement,
not an assumed array size. Replaying a fresh prefix with an immediate exit
at an undecided probe or fill can expose an independent obstacle. Retain
the separate stop or the sites reached on completion, and local checks.
Do not reuse its path state, pending branches, return facts or instruction
allowance for a real proof.
For a store through an incoming pointer, the independent question can
instead grant separation from the stack, ROM and sampled inputs. Discard
RAM facts that might alias it. The observed prefix of output offsets
does not establish the size of the object or any callee-wide effect.

For a decimal formatter the precision cap is local, not an output bound.
Track the carry byte, point, directional padding loops and counted copy.
The count passed to a DBF loop entered at its test is the low word of
the cursor difference plus one. Require no truncation before deriving a
copy bound. Under ordered scratch pointers, a single sign contributes to
the result and the full destination span but not to that copy. A stack
window between direct frame references is not proof that every path
stays inside it. Keep this evidence separate from register preservation.

Copies of one ranged stack cursor have a common unknown displacement,
not independently chosen endpoints. Only a full copy or a fixed offset
keeps that exact identity. A varying addend still translates the upper
endpoint by at most its maximum. A backward update can establish a one-sided order
if an intact earlier byte stops propagation and cannot itself be skipped.
This can bound the difference without making either pointer concrete.
A separately bounded low word is enough for DBF itself, but its unknown
high word stays unknown on exit.

For a conditional selector update, the arm with no index can still have
the original sentinel. Do not forget the sentinel and the selected index
at the same join before the default test. Word indexing and long indexing
require separate checks, especially after extending and scaling a selector.
Retain the scale through an intact byte lane only if the whole interval
survives narrowing. A word reload cannot use that lane as a complete
index. If two fields come from one small selection, consider each possible
value once rather than combining unrelated choices of its fields.

Use a signed long interval for a count only after a full-width definition
or comparison. A partial word cannot supply a long count. At a bounded
fill the union of writes matters for noninterference, the intersection
for known bytes. The last arithmetic update defines the flags. In
particular SUB of one from the signed minimum sets V and BGE exits.
An intact, live long can carry a signed guard across a nested call.
Infer a summand's bounds from a tested sum only when no possible sum
wraps. A negative sign alone does not bound an ADDQ/BNE fill tightly
enough. The same long may be read again after the loop: keeping the
stacked PC safe and keeping the input intact can require different limits.

If a reduction first subtracts the remainder modulo the chunk width, all
later nonzero counts are positive multiples of that width. Subtracting a
whole width cannot wrap. Derive the width and maximum number of chunks
from the instructions, and keep the requirement that the live registers
and iteration slot survive intervening calls and stores explicit.

In a signed threshold loop the zero after the positive powers of ten
does not stop a negative input. Follow only the decoded stride within
the same mapping. A later read of the signed minimum bounds the stores
even if the chunk is reloaded each time. It is not an extension of the
table. Check the whole resulting range of stack cursors, not just one
possible length or the final copy count.

For directly attributable TST.W reads a zero maximum fixes the whole
word. Neither lane may overlap a write. This proof sits between coherent
RAM and explicit byte values. A test of a different width cannot use it.

Only a further pass may consume explicit `--byte` values at directly
attributable byte tests. Keep sampled bytes separate from all written
bytes and all declared words. A zero written during startup cannot
establish a permanent transport mode. Instrument the real byte read
when requested; never replace the input with its declared value.

Runtime watches open after the actual save and close at the matching
reload in that invocation. Test intervening stores against both ends of
each circular 24-bit interval, even when the reloaded value is unchanged.
Report missing coverage separately. The watch does not see external
stores and cannot establish a static target.

`--word` is a separate contract on a physical 16-bit read. For a mutable
selector, list constant and unknown writes to witnessed addresses and
state changes in each case. Do not infer a bound from those sightings.
Require a compatible declaration for every incoming selector address and
reject conflicting known writes. For a loop, enumerate each induction
value below the declared limit, not just the multiples allowed for the
limit itself. Discharge the resulting writes only if the stack avoids all
of them. These facts do not enter discovery or the earlier score tiers.

An indirect instruction still has a null `target`. Its `candidates` are distinct destinations.
Only `complete: true` and a decoded instruction at every destination count as resolved.
For indexed dispatch, `tables` gives the first slot address, the width in bytes and
the ordered `targets` (including repeats). Several callers may pass different tables to
one dispatch. A bounded selector can establish the complete set; a return path that
skips over inline offsets can identify possible callees but cannot prove a bound. A
state word indexing offsets directly behind a jump can also suggest labels when the
first offset skips the entire array and all the others point to code beyond it.
`state_word` names a witnessed base register and displacement when a loaded
word directly selects a byte offset. The slot guard is then an even, in-range
value, not an assertion about RAM. A signed upper bound alone does not exclude
negative selectors. For a selector from 4(SP), independently established caller
pushes on every incoming path can settle that question.
Jump destinations normally stay labels. A called dispatcher that jumps through
several pointer tables can also reach independent routines with their own matched
frames. A gap after a return must be entirely accounted for, either by framed
routines or by a bounded group of helpers with known callees and matching stack
cleanup or a verified shared suffix. An address taken for a register call can
also identify a separately framed function without proving the register survived
an intervening call. `table_slots` counts each mapped slot only once.

Use `--ghidra CAPTURE` for a separate Ghidra project initialized only from the ROM,
its maps and the declared roots. On first use this needs PyGhidra 3 and
`GHIDRA_INSTALL_DIR`. A cached reference must match the input digest, mapping,
vectors and roots. Ghidra's independently discovered listing is distinct from its
SLEIGH decoder applied at other aligned addresses. `listing_targets` records the
machine edges, `switch_cases` the decompiler's higher-level view, which can include
a default reached by a separate guard. A tail jump classified as a call by Ghidra
can have the same destination. The JSON keeps both differences for review.

`ir` on raw 68000 code uses the recovered transfer graph, not the contiguous `funcs`
size. Unknown destinations remain explicit, including a default edge when indirect
targets are incomplete. Inputs 0–7 are D0–D7, 8–15 A0–A7, 16–20 the XNZVC bits,
21 the upper SR and 22 the inactive stack pointer. `sp0` denotes A7 on entry.
Memory accesses are big-endian and retained in order even when a load looks dead.
These are instruction semantics, not a simulation of bus cycles, peripherals,
alignment faults or asynchronous interrupts. `m68k_raise_if` marks synchronous
exceptions; the graph describes the normal path, not execution of a handler.

Calls expose the machine register inputs, stacked PC and status, not a guessed C
argument list. `call` and `.high` stand for the D0 and D1 outputs. Other register
values and SP after the call require callee evidence or become undefined. `return`
uses the same D0/D1 convention, with the popped PC and other changed values shown
alongside it. Raw `diagnostics` reports unsupported instructions, unresolved jumps
and uncertain stack adjustments; an empty report is not a behavioral verdict.

Raw C uses the same instruction lifter but materializes state at block boundaries.
In particular it does not use a predicted callee's clobber mask or stack adjustment
to execute a call. It stacks the real continuation and dispatches on the calculated
PC, including for returns that edit or discard that continuation. A jump to a block
not in the selected unit reports `M68K_UNMAPPED`. The standalone `sub_...` definitions
run local edges and return `M68K_TRANSFER` to request dispatch elsewhere. The
`unit` dispatcher shares a block budget across all calls. Unobserved loads are
still bus operations. A conditional value carries only the chosen arm's uncertainty;
undefined flags remain marked until overwritten or consumed. Synchronous exceptions
return a vector and faulting PC, not an emulated exception frame.
For local loops and forward conditionals the C follows lexical control flow.
Every block remains addressable through the resume switch, even inside a loop.
Register and load names refer to the current block, not inferred source variables.
Only group CCR updates when all affected bits match the same operation; an
intervening flag write can require independent expressions instead.

## The climb

The loop that improves the decompiler climbs one number: how many functions come out clean. `tools/climb.py` counts
them in programs that we compile ourselves, with their debug information as the truth. It needs no benchmark, so it
runs anywhere, and what it measures cannot be learned by heart.

```sh
tools/climb.py target/bloodcomp                    # builds tests/fixtures/*.c with gcc, clang and aarch64-linux-gnu-gcc at -O0 and -O2
tools/climb.py target/bloodcomp --base OLD --tests --programs DIR --sources ROOT   # also the pairs NAME and NAME.dbg in DIR
./autoresearch.sh                                  # build, `blood test`, then the count as lines `METRIC name=value`
```

A function is clean if its text in `fragments FILE` passes on four axes:

1. Behavior: `roundtrip.py --readable` compiles it again and gets the same results. A function that the round trip
   cannot call has no say here.
2. Signature: as many parameters as the source has, a result exactly if the source has one, and no type among them
   that `tools/check_types.py` calls `wrong`. A `vague` one passes.
3. Shape: no more `goto` than its source has, with those of the functions that were inlined into it. `--graphs` asks
   for the graph of the source instead, with DecBench's parser.
4. Nothing admitted: no `UNMODELLED`, no `// Note:`, no `unknown_` input.

Functions with structures by value or variable arguments, and copies that the compiler made of a function with other
parameters (`.isra`, `.constprop`, `.part`), have no signature to compare with and are counted apart. `climb.py` has
no comparison of types of its own: it imports `check_types.py` for how to read a type from debug information and for
the verdict on each parameter and result.

Below the count, `climb.py` lists the functions that fail one axis only, by cause, the largest group first with three
examples. With `--base OLD` it measures both binaries, and the exit status is 1 if a gate fails: a function is WRONG
that was not, a result that the source has is dropped that was not, a file fails or takes more than three times as
long, fewer functions are clean, or more numbers became pointers than the other way round (the rule of
`check_types.py`). `--json FILE` has everything about each function. `CLIMB_BASE`,
`CLIMB_PROGRAMS`, `CLIMB_SOURCES` and `CLIMB_PYTHON` (one with pyelftools) say the same to `autoresearch.sh`.

CI runs the built-in comparisons in four slices. For each `N` from 0 to 3, run
`tools/climb.py NEW --base OLD --shard N 4 --json shard-N.json`. Each program stays on one machine
for both binaries and any timing recheck. `tools/climb.py --merge-shards shard-*.json --metrics` needs
all four reports and applies the same gates as a single run, not a separate threshold per slice.

The loop:

1. Measure, and keep the binary as the base.
2. Take the largest group of functions that is one step from clean, and read its examples.
3. Find the general cause in the decompiler, not in the example.
4. Fix it, with a test that fails without the fix.
5. Measure again with `--base`. Keep the change only if the gates hold and the count rises.

DecBench stays the check from outside and is not the goal: its development set before and after a change, the
holdout set once per pull request. A change that raises the count here and lowers a score there needs an
explanation before it is merged.

A goal to paste after `/autoresearch` or `/goal`:

> Raise `METRIC clean` of `./autoresearch.sh`, with `CLIMB_BASE` set to a build of the commit you start from. In each
> round, take the largest group under "one step from clean" that you have not tried, read its examples with
> `target/bloodcomp fragments FILE NAME`, find the general cause in the decompiler and fix it with a test that fails
> without the fix. Keep the change only if `./autoresearch.sh` exits with 0 and `clean` is higher than before;
> otherwise undo it and write down why. Never treat a file, a name or an address specially, never remove a note, a
> parameter or a result without proof in the code, and never change `tools/climb.py`, `tools/roundtrip.py` or a test
> to pass. Stop after three groups in a row that gave nothing, and report the causes that are left.

## DecBench

Use the [external sample kit](https://github.com/Noelo-Lab/decbench#compete-externally).
The kit includes malware. Never run its binaries. Use a fresh unpacked kit:

```sh
kit=decbench-evalkit-sample-set
tools/evalkit.py target/bloodcomp "$kit"
python3 "$kit/package.py"
```

`fragments` marks each extracted definition with `// Function: NAME @ 0xADDRESS`.
Use a name or an exact entry address. A Thumb address may include the state bit.
In stripped Thumb code a supplied start can split an estimated range, but not a
sized symbol, inline data, a wide instruction or an IT block. Unmatched addresses
are reported, never replaced with the enclosing function. `local_` offsets are
hexadecimal distances below the incoming stack pointer. `unknown_` externs and
`UNMODELLED` comments identify missing information.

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

## Comparing stripped files

This takes ELF files only. Use a separate directory in `target/` per sample. Keep the original as `full` and
use `strip --strip-all -o stripped full` there. Other architectures need their own `strip` and `objdump`. With
`pyelftools`, the two headless Python APIs, `GHIDRA_INSTALL_DIR` and a build of the revision under test:

```sh
for tool in bloodcomp ghidra binja; do
    python3 tools/compare/collect.py "$tool" target/bin/*/stripped --binary target/bloodcomp
done
python3 tools/compare/score.py target/bin/* > target/results.csv
```

The CSV compares `.text` entries against sized function symbols and instruction boundaries against
`objdump`. An instruction only counts for a tool that found it to be code, which for `bloodcomp` means that it
lies in a function. An unmatched start is not necessarily spurious. Signature and text comparisons use only
functions all three rendered. Warnings are tool-specific; neither short output nor a clean listing
proves correct behavior. For timing and peak memory, run one input per process.

## Decisions

- The output must never be silently wrong. What has no model prints as `UNMODELLED("...")`, which
  stops the program, and what cannot be traced as `UNDEFINED` or a `// Note:`. Arguments and results
  too many are harmless, missing ones are not.
- `UNMODELLED` does not end a function: whatever the machine code does after such an instruction follows it in the
  output, too (`Tree.Asm`). Only an instruction at the end of a block that control never gets past ends the statements
  there (`Tree.Trap`, for example `ud2`).
- Where the code goes on in something that the graph does not have (`Graph.gap_behind`: an instruction that cannot be decoded, the
  end of the function, a jump to nowhere), the block ends with an `UNMODELLED`, too. A note alone would let the program run on.
- A flag has a value only if the processor's manual defines it after the instruction. The parity after `andn`, `blsr`,
  `blsi`, `blsmsk` and `bzhi`, sign and parity after `bextr`, `bsf`, `bsr`, `tzcnt` and `lzcnt`, and everything but
  carry and zero after `bt` and its relatives are not traced, even where one processor sets them in a known way:
  another one does not.
- `bsf` and `bsr` leave the register alone if the source is zero. Clang and rustc count on that and put the answer for
  zero there first. The output only says so if the function has put something there itself (`Lifter.kept_without_bits`),
  and, for reading, if that is a number or nothing in the same block has looked at it since. Otherwise the instruction
  comes from `__builtin_clz(x)`, whose result for zero C leaves open. In a loop, both only show once all of it is lifted
  (`Lifter.decide_scans`). Nor is there anything to say where each way to it rules a zero out (`is_set_in`).
- `decompile` is for reading and may guess that data is text. `unit` is exact: it keeps data byte for
  byte, in assembly, with labels, and leaves in `rax` what the original does.
- That guess goes by the bytes, and a table can begin like a text. So an address shows as itself, with the text in a
  comment, in all functions, once one of them shows that there is more than a text (`src/emit/unit/tables`): it adds an index that
  can be larger than the text, goes on by several bytes in each round of a loop, loads a number that ends behind the text,
  or compares the address with another one or subtracts them. An index that only picks single bytes, and a
  comparison of two addresses that the function has itself, count in that function alone: many loops read a text that way,
  and in `git` one of them would take `"refs/heads/"` from all others.
  When a call passes two distinct fixed addresses in the same text, up to and including its terminating zero,
  the caller keeps both addresses. A callee can walk from one to the other. An argument that a library function
  reads only as a string can still be a literal: the linker can share the ends of independent strings.
  A known wide-string reader keeps the address and can show a comment in the target's code units. Reads that go
  through initialized pointers, cross a terminator, or expose storage can rule out a replacement without proving
  any encoding. A guess at wide text for an otherwise untyped escaping address is marked as possible.
  `decompile` and `fragments` can show a short suffix or the empty string beside its original address.
  For writable data, `initial:` describes bytes in the file, not the value after a write. A long preview
  shows both ends and the byte count before the zero, once per address in a function. A known access
  that crosses that zero rules the preview out, even if the access starts earlier than the text.
- An argument of one letter or none is a literal only if the callee reads a text there: a library function or a format says
  so, or a function of the file hands it to one of these, or gets a longer text in another call (`src/emit/types/texts`). That
  function must not do anything else with the address: no store, no return, no index, no loop over the bytes, no
  comparison with another address. A loop is no evidence, wherever it ends. Texts of two letters also count where they
  stand among others, as `World.clear_text_at` has it.
  Not every `const char *` of the C library is a text that is only read: `strtol` says where it stopped, and `argz_count`,
  `mq_send`, `re_search` and others get a length (`length_argument`, `needs_more`). If the library gets new ones, look there.
- Of what the loader makes read-only (`PT_GNU_RELRO`), only addresses and the tables of the linker are constants
  (`Image.is_fixed`). Dynamic loaders and static programs keep variables there that they set early, and the file has zeros
  for most of them. An address that the program itself writes over is a variable, too, once that code is analyzed, but
  not if it does so through a pointer that it gets as an argument. That does not show. If only some functions are asked
  for, a message on standard error names the addresses that were not checked.
- Loads from the linker's table of addresses (`.got`) turn into the addresses, also if the slot only shows once all of a
  loop is known, or if the code chooses between slots (`src/lift/slot_loads`). A unit only has the table itself if the address
  of a slot is left over somewhere (`src/emit/unit/data.data_sections`). A slot in memory that stays writable is a constant until
  some function writes there or gives out its address (`World.written`); whoever relied on it is analyzed again. With only
  some functions asked for, not all are searched for that, and a notice names the slots.
- On ARM64, `x29` and `x30` next to each other on the stack are what the function saves, unless it does not load them
  again and a pointer leads there, or it gives out the address of the two (`src/lift/slots.stack_uses`). Then both are values.
- Who gets the address of a member can go back to the fields before it (`src/lift/members`). So what is below an address
  that the function gives away is part of the same object if a store there has no reader, if the code loads a number from
  there that it would know, or if it keeps a value there although a register that calls preserve is free. This only counts
  once others have the address. All of the object then is one array. What a store that nobody reads could also be, an
  argument on the stack, is passed as well if nothing rules that out.
  In unoptimized x86-64 code, clearing the x87 registers before a return does not make a reload of a local below a buffer
  evidence that the local belongs to it. An explicit step from the object to the member still counts.
- `unit` declares everything it reads through pointers `volatile` and keeps loads in their order
  (`Func.keeps_order`). Another thread or a signal handler may change memory between two reads, and
  then the C compiler must not merge them. This costs 0 to 30 % of the speed.
- The first lines of a unit say how to compile it: `-std=gnu17 -fno-strict-overflow
  -fno-delete-null-pointer-checks -fno-strict-aliasing -fno-builtin`, and for programs with a fixed address the
  link options. Nothing marks the addresses in the data of those, so the data has to stay in place.
- GCC 14 and Clang 16 take no integer for a pointer, and no pointer for one of another type, unless there is a cast.
  `Expr.record` has what `Expr.type_` cannot say about the C type of a text: a structure or a function. `-std=gnu17` is
  for `()`, which leaves the parameters of a function open that nothing is known about.
- `-fno-builtin` is there because of a defect of GCC (13.3 and 16.2): it takes a string whose address was kept in an
  `int64_t s28[1]` for one inside that array, so `strlen` gives at most 7. Without the `volatile` in the declarations
  of a unit, `strcmp`, `strchr` and `sprintf` are folded the same way, so the flag is not just for `strlen`.
  With the flag, Clang no longer knows that `setjmp` returns twice, so the declarations of such functions say it
  (`RETURNS_TWICE` in `src/emit/expressions/expr`).
- Where the stack pointer is rounded down to more than its usual alignment, the array `frame` gets that alignment, and
  each place in it stays a fixed one. Any other address that code rounds that far is computed when the program runs
  (`Lifter.rounded_place`), because it can be anywhere in an array of the function. The trackers in `src/lift/*/frame` have
  the same rule, and `frame` then starts at the lowest place that the stack pointer has.
- Units include no library headers, because programs define functions with the names those declare.
- `fragments` starts with the definitions of the helpers that its functions use, the same as in a unit
  (`helper_definitions` in `src/emit/unit/unit`). Two kinds need the whole file and are only declared, with what they compute:
  the distance of a thread's variable, and what an exception leaves behind (`DECLARED`).
- Code without a purpose does not survive a compiler. That argument decides what is an argument, a
  result or an outgoing stack slot, except where an instruction may be there for its flags.
- Callers decide what a function returns, and how many words it takes on the stack. Its own code counts if nobody
  calls it. Guesses never confirm each other.
- A word on the stack only shows that all argument registers are full if the code stored it for the call. Clang moves the
  stack pointer with `push rax`, and GCC touches the stack with `push rax` and `pop rax` before a call that does not
  return, whatever the register holds. So a pushed register that no instruction has written is room and not an argument
  (`Lifter.is_room`). The same goes for `rax`, `r10` and `r11` if they were read since they were written
  (`Lifter.idle`), but only directly below a saved register or the return address, where a compiler makes room
  (`Outgoing.padded`), and not if the code has set all the registers before that word or stores something else there
  (`Outgoing.reused`). `unit` does not ask at all: a function that swaps its first arguments and passes the rest on looks
  to its callers as if it took two, and then only the word on the stack keeps the other arguments. The same function loses them when
  reading, as it always did where no push stood there by chance, on ARM64: `f(b, a, c, d)` through a pointer is the same
  code as `f(b, a)`, and if nothing calls the function, nothing shows the difference. A caller that leaves a register with nothing only
  shows that there is no parameter if it sets no later one for the call: Clang skips arguments that the callee ignores. Two paths
  can also share one call and give it another number of arguments, as with two formats. GCC and Clang only do that if the
  words on the stack are all that differs. So a place that the function never reads itself holds an argument as soon as one
  path writes it (`Lifter.is_room`), and what one path puts in a register is one if an argument with a name differs, too
  (`World.differs_by_path`).
- A call through a variable takes at least what the function takes whose address is in there at the start, or in the first
  entry of the table (`World.starts_with`). Another one can come later and take more, so a function that only jumps there
  (`is_only_jump`) has a note if a register is left. If nothing is in there, or only a function that never returns, such a
  function hands on all it gets, up to the first register that some caller leaves with nothing. Where numbers have registers
  of their own, `unit` also keeps possible words at other calls through pointers, even behind an argument that a caller
  changed. It waits for the limits from the whole chain of callers (`World.possible_words`). A known pair
  or a 64-bit integer result on ARM32 can supply its high word without a move, even if a shorter path
  clobbers it before the same call. This also applies when the paths meet at the callback itself.
  A unit assigns `UNDEFINED` on the missing path rather than reading an uninitialized local.
  Registers inherited from program startup can only hold three words and no floating-point numbers;
  `main` can still prepare more arguments itself. Only after discovery has settled the function bounds
  can a conditional jump back to the entry be told from a tail call. A backedge in the function's
  own cold part is still local. A direct call or jump from another function rules out the startup
  bound and a forced `int` for the first argument, even when a named unit omits the caller.
  A word supplied through a wrapper survives a shorter call on another path, even behind a changed
  argument or a register loaded with the callback address. This includes writes before a branch.
  A flag can be preserved, replaced or computed from an earlier flag across a jump. After an
  increment a carry test still sees the preceding comparison, even when an incoming operand
  is first updated after a jump. A test alone does not show that a word was prepared.
  Testing one copy of a target can guard all prepared copies, even those after the transfer
  register. An incoming address can also be an argument when a separate register fills the
  row up to the copy, even with that same address. On the payload-only arm of a word-only
  callback, the selector and repeated bounds on the cursor do not establish more arguments.
  An independently guarded register still counts, even if it holds the same value as the
  cursor. A first double can still be for the callback when the code stores it as well.
  Neither untouched nor clobbered earlier registers establish that a later scratch store
  is an argument. An input restored across a call can follow the resulting argument prefix
  even when read in the callback block, but cannot by itself fill an earlier gap.
  A register clobbered on the short path limits guesses, but cannot cancel a write for a
  different callback. In `unit` the short call has `UNDEFINED` where
  startup or a previous call supplied nothing. Every copy of one such input still has the same value.
  Reading follows untouched words through wrappers after inference, including wrappers
  lifted again before a caller was discovered. An omission note cannot change a signature.
  A named query also looks through short wrappers, following the argument
  registers left in place even when the wrapper changes others. Short forward paths can rejoin
  before or at the transfer. A return supplies nothing on that path; a call in a shared suffix
  kills the earlier writes on all paths through it.
  A saved copy of the callback address does not show that the argument register still holds it after
  another call. `unit` also hands on words at a call of a function of another file without a prototype, if there is no
  other call. Reading has a note for the latter, again only where the function does nothing else: in libssl, 15 of
  those 28 calls did lose an argument, but
  only 2 of 199 others. Counting what a caller has set in another block as an argument was tried, too, and cost 93 clean
  functions. It may only do so once everything has settled without it (`World.open_jumps`): before all callers are known,
  that would be all registers, the callers would hand them on as well, and functions that call each other in a circle
  would keep them for good. In SQLite, five functions had six parameters that way. In a query by name, only the callers
  are analyzed, and not what calls those (`Scheduler.witnesses`). So what a caller was called with itself counts as a leftover
  there if something else calls it, and there is a note.
- A function that is nothing but a jump to one of another library (`World.passes_on`) hands on all that it was called with, and
  no C function can say that unless the other one's parameters are known. So a `unit` has the jump itself (`emit.jump_output`),
  and nothing in C that defines it. Everywhere else, the function is C with a note. A call of it is a call of the import by
  another name (`World.stands_for`): what callers do with the result counts for the import, and what the jump itself does with it
  counts for nothing. `Lifter.is_as_given` decides about "nothing but": registers for stubs and for the linker's tables may change,
  arguments and the stack may not. For MIPS and for PE files, a unit has the C function and the note as well.
- A function that changes one register and jumps to an import can pass on stack arguments without ever reading them:
  the code can be identical for one argument and ten. Without a prototype or a caller to show how many there are,
  `unit` can lose those arguments; reading mentions them only when it already warns about a register left untouched.
- The function in the variable also says what such a call returns (`World.shape_of`): that a number goes in shows nothing. In
  `[rdi + 0x3000]`, the number is the place of a member, so an address counts only by itself or beside an index, and in a
  section for data. What an earlier call left in a register ends what is handed on (`World.left_over`), with a note. If a
  function that the file exports has no caller in it, nothing shows whether numbers go along, and there is a note for that
  (`Trimmed.unseen_numbers`). Those that only a table leads to have none: in SQLite, that would be 4 notes, all of them wrong.
- A number that a function only hands on to one without a prototype shows nowhere but in its register. That the function also
  calculates with it or stores it (`own_number_widths`) says that the number is there, but not that the callee gets it: after
  `p->x = x; notify(p);` it is in the same register. So reading has a note that names the register, at most one for each
  function, and only if the function has numbers itself. Functions that only jump on to an import had one, too, and about 44 in six
  libraries were all wrong. The helpers of compilers for complex numbers and for 128 bits say how many they take
  (`numbers_of_helper`). Without the limit, 160 of 784 functions in Pango
  had one. Passing the number in such places was tried: of 1063 calls in generated functions, 127 more were right, but
  52 more got too many. In `unit`, one argument too many does no harm, so it hands on all that every caller has
  something in (`src/lift/inference/held.blood`), and all eight if nothing in the file calls the function. As with the words, that comes
  only when all callers are known (`World.open_jumps`). Without the limit, callers had to pass registers that a call had
  emptied: 117 more `UNDEFINED` in Pango when words had none. What is handed on that way does not show that a function
  returns a number.
  A call through a pointer gets fewer: in a kernel, no function takes any (`untouched_tests`). So there it only counts what a caller
  certainly has as a number, and nothing if no caller has put one there (`World.certain_in`). Without the look at the rest of the
  register, what a function had cleared or copied memory with counted as well, in zlib and libstdc++.
- Compilers make a number that goes to several places of a call once and copy it, so `unit` passes one that is the same as an
  argument before it. What is left from exchanging two registers or from a calculation looks the same: `__mulsc3` got up to six
  numbers instead of four. So reading only does that for a constant right after the same one, if nothing else in the function
  has that value (`World.passes_copy`), and has a note otherwise.
- For x86-64 and ARM64 ELF, `decompile` and `signatures` can follow a table of callbacks through registration
  and a copy into a dispatch frame. The dispatcher has to use both words from the same call. This recovers
  the tag and payload of jq builtins together, not the source-level names of the fields. A writable table,
  an incompatible target or a broken link between the writer and the reader gives no such evidence.
- On 32-bit machines but i386, a function also returns two words if all its callers only return both, up to callers that
  nothing here calls (`World.only_hands_on`). Each return has to have a second word that is there for nothing else
  (`fills_second`): behind a system call, the register can still have an argument.
- Where ways through a function meet before a call that is guessed, a register holds no argument if one way leaves in it
  what the function was called with, every other way only what it needs for itself, and a caller leaves that register
  with whatever another call left in it (`World.limits`). It counts like the untouched register then (`held_input`),
  but not for `unit`. Without such a caller it stays: the other way may have set a real parameter anew.
  Behind a register that a caller shows to be empty, only what some way has put in its register and not read again since
  (`ir.Call.made`, from `Lifter.note_made`) is still an argument. That goes by registers and not by values, because one
  node stands for a constant wherever the code uses it.
- Slots can stand for every field of a `va_list`, so that only saved registers and the stores that fill in the list are
  left of a function with variable arguments. `partial_save` (x86-64, also where Clang stores both offsets at once) and
  `saved_rest` (ARM64) recognize it by those.
  On x86-64, only a function with variable arguments tests `al` before it stores vector registers. That test shows them also if
  nothing is left of the list (`skips_numbers`), and the output stores the registers without it, since C has no name for `al`. If the
  function saves only those, the area begins below them, on the other side of the stack cookie (`saved_numbers`).
  Code without vector registers, as in a kernel, does not set `al` for a call either. A function of the file that never saves them
  (`Variadic.has_no_numbers`) gets none, whatever `al` says.
- A `long double` in a list is at a multiple of 16. If the list is gone, the rounded address of an argument on the stack is all that shows
  which one it is, and `settle_rounded` puts in the place that it always has. On ARM64, those of 128 bits still come out wrong.
- Many library functions with variable arguments say in the others how many there are: `abi.variadic_limits` has the most that
  one looks at and which argument decides, and `abi.variadic_uses` what that means on Linux. `execl` has a null pointer, and
  `syscall` the number. What the last instructions put in a register for nothing but the call stays, as the 0644 of
  `open(p, O_RDONLY, 0644)`, up to the most there can be (`World.end_arguments`). A command that makes the kernel ask
  whether the others are zero needs all of them, or the call fails when it is rebuilt.
  Only files that are surely for Linux get this (`elf.Image.is_linux`), since 0x200 creates a file on FreeBSD and only cuts it here;
  `execl` and `makecontext` are the same everywhere. On 32-bit ARM, a guess that can be an address on the stack stays with all
  the others: only that it goes to a call shows a list of arguments that a function starts for itself (`forwarded_list`).
- That code shows a result by what it leaves: an instruction that writes a register which nothing reads again on the way
  to a return is there for the caller (`src/lift/inference/trails`). A copy counts, too, if the code could have read the register that
  it came from, and so does a sign extension to 64 bits when only the lower half is read. What was put in a register
  before a call that leaves it alone may just be an argument, so that only counts if nothing else shows a result.
  The stack protector's check leaves a zero for nobody.
- `unit` returns more than callers in the file ask for where the code may have put it there, since other files can ask
  for it. `decompile` does so only for functions without callers.
- On x86-64 outside of Windows, `unit` also counts `rdx` after a product of two words, a sign extension into it and an exchange of
  two registers (`Lifter.makes_second`), if nothing reads it or the flags of the product. GCC's `-Oz` has the same code for the
  upper half of a product and for both halves exchanged, so that shows two words. A division leaves both of its results in any
  case, so its remainder does not count, and neither does a quotient that an exchange for size has moved to `rdx`.
- A number that a call left is a result unless the code wrote the register again. If every way to a return puts a word in
  the other register after that call, and looks at it, either can be the result. Where a caller that nobody knows could
  ask (`World.may_be_asked`), `unit` returns both on x86-64. C cannot do that elsewhere, so there the number gets a note.
  What the call itself got does not count as such a word: without optimization, numbers pass through `rax` on their way.
- Whoever puts a number back that a call left, and has none of its own, shows that the call returned one, even if the callee
  seems to return a word (`note_put_back`). That has to be noted before `World.finish`, which keeps only the result.
- With what GCC knows about functions in the same file, a number can stay in `d0` over a call: `double r = p(x); add(r);
  return r;` is the same code as `return add(p(x));`. The word is returned then, with a note (`World.may_mean_number`).
- For the same reason, a word for the return can be in its register before a call. So what counts is whether the callee looks
  at that register (`World.reads_first`, `Lifter.puts_word`): if it does, the word was for the call and says nothing about
  the result; if it does not, the word is the result.
- A number that goes to a function of the image counts as one only if that does something with it on every way
  (`World.needs_number`). Callers leave out what is only read on a way that is not theirs. The signature of an IFUNC is a
  guess, too (`World.is_certain_signature`).
- Being an argument of a call shows little about what the call before it left in that register. It says nothing about a
  number unless a prototype asks for one (`World.is_given_number`), and a word that only a call to an unknown function
  may find (`World.lies_there`) is a result only as far as nothing shows that a number is.
- On x86-64, a number and a vector come back in the same register, and packed instructions work on numbers as well: `fabs`
  clears a bit in both halves. A whole register is right for both kinds of callers, so `unit` returns that whenever the function
  put something in the upper half (`World.upper_shows`), unless it has the name of a library function that returns a number.
  `decompile` needs proof: a load of 16 bytes from memory that the lower half has no use for, integers side by side, a constant, or an argument whose upper half the function
  needs anyway. If it calculates numbers in both halves, there is a note. Numbers in `xmm0` and `xmm1` go first, since C cannot
  return those together with the upper half.
- Records inferred from accesses are `packed` and `may_alias`: other pointers can reach the same bytes as another type.
- C has no pointer that runs from a register argument into those on the stack, although a structure can be split that
  way on 32-bit ARM. Such functions copy both into one array `frame`.
- On 32-bit ARM, `__aeabi_ldivmod` and `__aeabi_uldivmod` return four words. C only leaves those in registers
  as a vector, so units declare such functions with `pcs("aapcs")` and `vector_size(16)`.
- What a call leaves in a register that holds no result is unknown. Where ways through the function meet, it
  only counts if an instruction has moved it: a path that needs it otherwise does not exist.
- A branch shows what a choice with the same condition gave, also one with the opposite condition (`Lifter.past_branch`).
  Otherwise, what was in the register before seems to reach a return where it never does, and a function without a result
  shows one.
- A call does leave a register alone that the convention lets it change, if the callee is a function of the image
  and every way through it returns with what the register held (`Lifted.kept`). GCC relies on that between the
  functions of one file (`-fipa-ra`), so the caller's value lives on, in `unit` as a C variable. It holds across
  the functions that the callee calls because they were lifted with the same rule, and for one that is still being
  analyzed if no instruction that it can reach writes the register (`World.untouched`). It never holds across an
  import or a pointer. It does not hold for a callee of which some code was not lifted or has no model, because that
  code can write anything and return (`lifted_whole`): a jump with unknown targets, a table that seems to be longer than
  what was read (`Jumps.short_tables`), tables that did not settle, everything that makes a function open
  (`leaves_lifted`), and an instruction without a model on a way that goes on. The same goes for a call, a system call or a trap at the end of a function
  (`cfg.Block.is_unsure`), without a note: most of them do not come back. The call itself leaves nothing in the link register,
  and one through a stub of the linker leaves nothing in `x16` and `x17`, or in `r12` on 32-bit ARM, which the stub
  may write. `tests/fixtures/kept.c` has the round trips. On ARM64, an instruction without a model does not end this
  for the scratch registers that it cannot write (`kept_scratch`), if it has a definite destination, as `crc32`, or is
  for the system alone (`arm64.Insn.only_changes_system`): `sys`, `sysl`, the flags as a number (`mrs nzcv`, `msr nzcv`),
  and `msr` of a field of the processor state with a number. `msr spsel` is none of them, since `sp` is another
  register behind it. Nor does one that names all it writes (`arm64.Insn.only_writes_named`): the instructions on
  vectors and on single numbers, `fjcvtzs`, the ordered loads and stores of vector registers, and what SVE and SME have
  outside of vectors, apart from `addvl` and `addpl` to `sp`. A function with only such instructions without a model
  also leaves the vector registers alone that have their input at every exit, each half on its own, and the two
  registers for results. `x0` only counts together with `x1`: a function that changes `x1` and not `x0` may return
  two words, of which the first is what came in, and its callers take both from the call. Hand-written helpers that
  move an address in `x1` are of that kind.
- Jump tables: the check closest to the jump wins. Without one, entries count as long as they lead
  into the same function, and a note says so. The width of a byte, a shift and a mask limit the index, but are no
  check: compilers leave out entries for values that do not occur. If a table has no entry for the lowest of those that are left, it
  starts where entries begin to lead into the function. An entry in the middle of another function counts if the code there
  goes on in this one (`pieces_of`: a rare case that GCC moved away, in a stripped file), or if that is so for another entry in
  the same function. It also counts if a later entry is ours; then the note stays, since more cases do less harm than missing ones. The start of a function speaks for no entry before it.
  A table that GCC can have moved starts with the first entry that leads into the function (`first_label`), unless there is a table of functions, or
  memory that changes, before that. The table ends with the last entry that counts, and has the note if some are left. With any limit, an
  entry of a table of distances may also lead to the start of another function, which the case calls (GCC moves a call
  of `abort` there). A table whose first entry that is not empty is a function belongs to a call, also if that is
  this one, unless some entry leads into the middle of this one. One table ends where another starts, if that
  start is certain (`first_index`): with a check, on x86-64 where the distances count from the table itself, on ARM64 if the
  code has its address, and in Clang's code for x86
  (`is_from_clang`: the file names no other compiler, or the function has something that GCC never writes), where the instruction that loads the entry has it. In GCC's, an index of 32 bits that was made smaller before it got 64 has that, too. Any other one without a check can count from in
  front of the first entry, and the table in front of it gets its cases, too (`extra_cases`). On the way to those, what a register
  had at the start counts as unknown, or it would look like a parameter, unless something else needs it and it is one anyway. If the other table seems to start in front of the
  right one (`covered_tables`), no case but the first is certain. Then it counts as unknown only if parameters are on the stack as well. If a target of the last round is none any
  more, no jump keeps what it looked like with that code around it (`pointer_tails`). No range counts that is wider than 65,536, and neither
  does half a word: that is only the width of a type. A store between the check and a reload of the index only counts if
  `src/ir/alias` says that it can reach the place.
- Compilers let every `goto *` of a function end in one jump, with an entry of another table on each way (`src/lift/jumps/many_tables`). Its
  `switch` has the cases of all tables, one behind the other, and each way brings its index plus where the cases of its table
  start (`case_number`). `ways_to` follows phis and choices, also those inside of an entry's address or in front of what is added to
  it (`Turn`). Where a phi chooses the table and another its index, the same way limits both, even when the code widens the index
  after the phi, or chooses a mask with the table and applies it later. Otherwise the mask of a longer table lets the jump read
  past a shorter one. An index that all ways share stays outside of the phi. A table that a way reads and no part has gives no
  number at all, so the `switch` stops with `UNMODELLED("goto *")`. If some way has no table, the note says that cases are
  missing (`open_jumps`). If that is so from the start, its targets are unknown. A call through a pointer it is not, because the other
  ways lead to labels (`holds_labels`). Where a jump leads straight back to its own block, a phi there has itself as one of its values.
  That says nothing new (`new_arms`). Mostly such a way is a wrong one, from a table read too far, but it must not hide the others.
- A jump through a slice of a table does not end the table for another jump that reads it and others. The rest of its
  bounded range still counts if it leads to instructions of the same function (`complete_slice`). What `|`, `^` or a factor
  leave of the bits only says which entries a jump takes, not that a table starts with them (`takes_part`). None starts in the
  middle of a variable that the file names either, and the table ends with that variable, but the name does not say which indexes
  occur. No table ends behind its first entry, because no compiler makes one for a single case: that is a jump which leaves this entry out.
  Without these rules, the jump from the front loses entries, or reads on into the table of another function, and the false ways
  from there can hide what the other jumps read. One jump can also read a slice on one way, and on another the whole table with an
  index that has no range. Without names, that looks like two tables, so the read goes on there while the addresses lead into this
  function (`read_limit`). At worst, some cases are there twice. Where the range of one part is uncertain, the switch
  checks each index against its own part before using the combined case number. An index
  outside that part stops with `UNMODELLED("goto *")`, not a case of the next table. This also applies where the sign
  bit can survive a mask: a negative index must not go back into the preceding table's cases.
  A null pointer keeps its place but has no case. A table carried around a loop comes from an earlier choice (`Turn.before`):
  it says nothing about a fresh index selected by the same block in this round.
- A check of a masked index can test only its high bits. For `i = x & 31`, the way where `x & 28` is zero has just
  four cases. Thumb code also shifts a single bit into the sign position to test it (`mask_check`).
- If the register with the address of a table has something else on some way to the jump, the table still counts if the entry
  comes from that very register and is added to it (`own_table`), with a note. A `switch` whose index is not found has an
  `UNMODELLED("goto *")` in front, because no case ever equals what it compares. If its table has just one known entry, the code
  goes there instead (`lone_entries`), as where a later round finds that the target is fixed. The note that this is a guess stays.
- Copies of one jump share a `switch` if they read the same entries of one table through the same registers,
  whatever the size of the table (`Hints.copies`). Tables with an entry for each byte do so at once, because no
  entry can be missing there; if the index gets more values than a byte has later (`has_byte`), they stop. Others do so once a round of lifting shows nothing new: before, some of
  the ways to a jump are missing, and its range is too small. Without that, an interpreter with a jump at the end of each
  instruction has a `switch` of all instructions in each of them. A shared jump that has lost its index, or reads two tables
  then, gets its own `switch` back for good (`lone_jumps`): Clang computes the address of an entry before the jump. Two blocks
  can end with the very same jump if one starts in the middle of an instruction. That is no copy, or it would lead to itself.
- Variables of threads: `call [rax]` with a descriptor in `rax` (`-mtls-dialect=gnu2`) becomes a load from the slot in the graph
  (`Graph.load_offsets`), since the function there changes nothing else. Compilers keep the descriptor's address in other
  registers or on the stack, so the search follows it back over all ways to the call. For i386, it goes on to the start of the
  global table: only the distance from any register would be the same for a member of a structure. Where a call in between may take
  a structure's address off the stack, `World.settle_calls` finds that out first. On i386, `___tls_get_addr` takes its
  argument in `eax`, and GCC counts on it to leave the registers of the x87 unit and `xmm0` to `xmm7` alone
  (`World.keeps_all_numbers`).
- A library or a PIE for i386 that was compiled without `-fPIC` has addresses in its instructions, which the loader puts in
  (`Image.apply_to_code`). The image has them as well from the start, so that calls lead to where they do in memory. A number
  is an address if it is at such a place (`Relocations.in_code`), and the offset of a variable of threads is a load from the
  place itself, which prints as `thread_offset`. Whatever else the loader changes there is noted (`other_changes`).
- i386: `call` of the next instruction with a `pop` right behind it sets the register and leaves the stack alone,
  since nothing keeps what is below the stack pointer. It asks for an address only if the code behind it takes that off the
  stack again, or if no function is known to start there: compilers for size also put a function right behind the call of it
  (`x86.Insn.asks_address`, `takes_address` in `src/cfg/discover`). The base of the global tables that position-independent
  code stores on the stack is private like a control word of the x87 unit (`Lifter.private`), so it stays a
  variable above an array whose address is passed on.
- The loader needs no section headers, so if there are none, or the file says that there is code outside of what they
  describe, `src/image/elf/outline` makes some up from the segments and the dynamic table, before anything else reads the file. What
  the relocations show, `.got` and `.plt`, it adds after those. Nothing else has to know. The names of sections are what
  readers go by, so what is made up has the usual ones.
- On ARM, up to four numbers come back in registers. Of a function that nothing is known about, only what the code does with
  them after the call shows how many (`World.find_numbers`): it calculates with one, stores it, or puts it somewhere else and
  back. That another call could find it, or that it is still there at the end, says nothing, and neither does any of them if the
  code uses the word that the call returned.
- What is in `xmm0` or `v0` when a function returns only counts as its result if somebody has put it there (`World.can_fill_vector`):
  the function on some way, a caller that gives it a number, or something unknown that it calls on every way. That a caller reads the
  register is not enough. In Linux 5.15, one function reads `xmm0` after `kernel_fpu_begin`, on a way that never happens, and what
  it calls leaves the register alone or calls through a pointer. That gave 32,000 of 59,611 functions a number that is not there.
- A function that loads both the stack pointer and the place to go on from one record goes on in a saved context (`Lifter.resumes`),
  and nobody knows whether it comes back. That is so for a jump and for a `ret`, also where ARM returns through a register that was
  loaded from there. A result that comes separately is an argument of the saved code. If the block behind such a call leads to the
  call, and both are reached on other ways, the call does not come back (`World.cut_false_loops`): a compiler that knew it put
  something else there, and loops in the source begin at one place. A `switch` in a loop can look the same with GCC, and is cut, too.
- In a linked Linux image for x86-64 or ARM64, `__bug_table` says which `ud2` or `brk #0x800` only warn.
  `do_warn()` runs the instruction and the code goes on. `src/image/elf/warnings` checks every entry, with or without file
  and line, with relative or absolute addresses. Without other signs of a kernel there is a note. A broken or
  ambiguous table leaves traps in place with a note, and does not prove that callers end there.
- A function never returns only if every way through its lifted code provably ends: in a call of something that never
  returns, in a jump to one, in an instruction that stops (`hlt`, `ud2`, `brk`, and for x86-64 the system calls `exit`, `exit_group` and
  `rt_sigreturn`), or in a loop without a way out (`lift.returns`, `World.stops`). A way out through code that was not
  lifted may return: a jump that nobody could follow, an instruction that cannot be decoded, a branch or a case of a
  switch that leads out of what the function has (`cfg.Block.is_open`, `lift.leaves_lifted`), a far jump, or a far or
  interrupt return, since the address that it takes from the stack can be the caller's (`cfg.Block.leads_away`). To take such a function
  for one that never returns ends each of its callers at the call, without a note. A function that takes the stack
  pointer from memory elsewhere on every way out does not return to its caller either (`Lifter.switches_stack`), as
  `longjmp`, unless it keeps the place of its own stack, as a switch between threads does, or takes its way back along.
  Functions that call or jump to each other wherever they would return do not come back either, since each of them
  only could after another one did. No analysis of one of them shows that while each still waits for the others, so
  `World.close_circles` takes the largest such set once nothing else changes (`WayBack.Through`), and has its members
  and their callers analyzed again. A member with a return of its own, or with a way that the code does not show, keeps
  all that need it returning. A jump to a function that never returns is no return: a preserved register that only
  changes on that way gets no note (`Lifter.changes_preserved`).
- One word on the stack, right where the stack pointer is, only counts as padding if a `push` put it there. After a `mov`, it
  is an argument if all registers are in use for the call. If not, there is a note, since Clang stores a parameter that
  nothing needs in the same place at `-O0`, with the same code.
- A function that only jumps to an unknown one leaves its own words on the stack to it, and nothing in the code shows that. Nine of
  ten such functions have none, so there is only a note if something speaks for it: a word that it reads or writes itself or
  gets from a caller, a word at all other calls of the callee, or a C++ name (`abi.words_by_name`). Otherwise the arguments
  after the registers are lost without a note. That goes for all machines, and where more than four registers hold arguments
  there is no note at all.
  In a chain (`f` calls `g`, `g` does something and calls such a function), 32-bit ARM takes its call for one of the import, with and
  without registers for numbers (`World.stands_for`). The words on the stack are then as many as any caller seems to have, so calls
  can show some that were only left there. x86-64 and ARM64 do not do that, and `decompile` shows too few of them.
- On Windows, the linker puts `jmp [slot]` next to the code for an import that was not declared as one (`pe_stubs`). Compilers
  end functions like that, too: for x86-64 with a prefix, for i386 without. There, a symbol with a name of its own keeps the function,
  and without symbols, what comes before and behind the jump decides. `cfg.leave_out_stubs` only ends a function before a stub
  if the code before that never goes on to it, and one that only is that jump means the same as the import. What comes behind the stubs
  stays, as a part of some function: GCC moves unlikely code there (`.cold`), and without symbols, only the jumps to it show that.
- i386 code shows how many words an import gets only by all its calls (`World.called_with`), and a jump leaves some of them in their place.
  A call through a stub gets as many as the longest one, as far as something was put there that no call has used up since
  (`Outgoing.fresh`). One call that finds nothing at all, also not in the words behind the first one, shows that there are none (`World.wordless`): `_errno` is often called
  between the arguments of another function. What a call only seems to take that way must not count as a use of the place
  (`Lifter.touched`), or the call that it is for loses it.
- For a fixed i386 library call, `decompile` shows the arguments directly when only the call can see the pushed words.
  Reads that supplied them keep their original order. A live spill, an address passed on to another reader or a partial
  access can keep the stack assignments in the listing. `fragments` and `unit` keep the original memory operations.
- An i386 callee in the same file can leave out its last parameters, but a call keeps the words that it copies for them
  (`copied_arguments`). Those have to be gone behind the call without anything reading them, also through `ebp`. A register only
  counts as one of the words that the callee reads. If another call uses a part of the space again first, it may take only what was
  replaced, and nothing that depends on the result of the first call: in `outer(inner(x), y)`, `y` can already be there. A
  call keeps the shorter row if that is not clear.
- On i386, a word on the stack without a value is padding of a structure if one with a value comes behind it for the same call
  (`Lifter.is_unset_part`). A register that is only pushed to move the stack pointer has no value either: `only_room` has those. A word that
  is not even written still ends the arguments. At `-O0`, a variable that nothing reads can lie behind such a hole, and would become one.
- The names in `cfg.NO_RETURN` count for imports: a stub of the linkage table, or a slot that leads out of the image.
  A program can have an `err`, an `error` or an `exit` of its own, so the code decides for a function of the image,
  also for those of the C library in a program that is linked statically. Names that C reserves (`__stack_chk_fail`,
  `_Unwind_Resume`) are the exception: compilers call these themselves and rely on what they do, and
  `_Unwind_Resume` returns as far as its code shows.
- Code that runs past the end of its function into the start of the next one, or only into filler before that, jumps
  there (`Graph.run_on`), as hand-written libraries do it: `strcasecmp` of glibc runs into `strcasecmp_l`. The same
  goes for the way past a test at the very end. That only holds with the stack as it was on entry
  (`World.check_run_ons`), and not on Windows, where the unwind tables list the parts of a function as if each were
  one. If it runs into anything else, a note says so. This needs an instruction at the end that nothing but the next one
  can follow. A call, a system call or a trap there is the end
  (`cfg.can_end`), because compilers put nothing behind one that does not come back, only filler or constants. If the
  code of the callee shows that it does come back whatever happens, a note says so (`World.comes_back`). To say so takes
  proof: a jump to an unknown place or to a function of another file that C does not describe may be the end.
- To take something else for a function cuts the one around it in two, which is worse than to miss one. For
  `src/cfg/discover`, only calls, the startup code and what the file says are certain. Any other address is judged by what
  the code does with it, or with the table that holds it (`src/cfg/follow`). If it jumps there, or takes the length of the
  code from there on, this is a label. If it reads what is there before it calls anything, and neither code nor
  data can give the address to code that calls it, this is a table. If it puts the address somewhere out of sight, the code from the last start
  before the address up to the next one decides: this is a label if that code also jumps through a register. An address
  at an odd place between two functions at multiples of 16 only counts if a function gets it or it is called, and in an
  image at a fixed place not if only a table holds it. On ARM64 nothing is followed, so all addresses there are out of
  sight. Position-independent code for i386 counts the places of its data from the global offset table. In an image at a fixed place, a number only counts as an address if code ends before it. Where the file does
  not say where a function ends (`Function.estimated`), that moves when another one is found behind it.
- Once no address leads to more functions, `Clues.split` looks at the code behind the end of something, which belongs
  to no function if nothing around it jumps there or past it. A function that others jump to counts if they do so at
  their end, with nothing of their own on the stack, and if it does not need what other code left in registers or on
  the stack. Otherwise it is a part that GCC moved away (`.cold`): a jump there leaves the stack as it is. If nothing
  refers to the code at all, it has to be at a multiple of 16 behind filler, of the kind that the program has between
  its functions, with no jump through a table before it.
- On 32-bit ARM without symbols, `src/image/elf/modes` follows the code first, marks what that reads as data, and guesses only
  about the rest. A guess never steps over code that only looks doubtful: behind that, it would begin in the middle
  of an instruction. What comes right behind the end of a function is another one, unless something shows that it
  belongs to that (`settle_lone`): a jump from there, a jump back into its middle, a jump through a register whose
  targets are not known, or registers that it needs. A32 wins where both sets make sense and four words in a row would
  run in any case (`is_plain_arm`). To check a change, compare `funcs` and `modes` of stripped files
  with `$a`, `$t`, `$d` and the functions of the same files with symbols, on armel, armhf and Cortex-M: a rule that
  helps one of them easily hurts another.
- In stripped A32 files a jump through a fixed table can reach labels of the same function. Follow the word
  selected by an integer read or a masked index, even through a separate address calculation or a spill at
  `[sp]`. Stop at the next table that code or a symbol names. At least one label must need the dispatcher's
  registers or frame; a separate pointer to a label is evidence against it. Without a known size, require a
  relocated table and a literal pool after the cases. Every case must dispatch through the same table again
  or give back the frame and return, and both must occur. Otherwise keep the function-pointer search.
  This does not settle a table copied onto the stack or a stream of addresses (`goto **p++`), see #359.
- Processors without long branches (`has_long`, Cortex-M0) use `bl` for jumps that go far, after a function has saved
  `lr`. The target is a label if the code there takes more from the stack than it put there (`lift.is_part_arm32`).
  Never take a function for one, or the code after each call of it is lost without a note: data behind a call that
  never returns can decode as such code, so one path that leaves the stack as it was is enough to keep it a function.
  What is found changes what else counts as code, so `find_modes` searches again until there are no more labels, up to
  five times. `Image.far_jumps` has the jumps.
- The x87 register stack is resolved while lifting, so `st(i)` is an ordinary variable. The control
  word is followed through loops; where it stays unknown, the instruction has no model.
- The x87 register stack is empty at every call. So what the code after a call uses and has not loaded itself,
  the call left there (`World.follow_stack`): where an instruction takes more than there is, where two ways to the
  same place have different heights, and where one return has less than another. Two values at a return are the
  parts of a `_Complex long double`, real part in `st(0)`. Only System V on x86-64 returns anything like that, so
  elsewhere a second value still loses the stack. If something was there before the call, it can still be there, so
  then nothing shows what the call left.
- One or two results in `st(0)` and `st(1)` don't occupy `xmm0` or `xmm1`. A caller can keep using a vector
  register across such a call if the callee's body shows that it leaves that register alone.
- How many values a function returns there is up to its own code. What a caller seems to need is a guess
  (`World.stack_results`): it only counts if every return just passes on what a call left (`World.passed_on`), or if the
  stack is lost, and never against a caller that calculates with `rax` or `xmm0`. For imports, that is the same.
  `World.stack_limits` tells the functions in between where a guess turned out wrong. A value that a callee does not leave
  is `UNDEFINED`, with a note.
- `ir.Call.extended` says how many values come off that stack again. The type of a call through a pointer and that of an
  import have to have as many, even if nothing uses them: otherwise the stack is full after eight calls.
- What rounds asks how the unit rounds (`Lifter.rounding`): also `fst` to 4 and 8 bytes and `fsqrt`, which depends on the
  precision as well (`x87_sqrt`). A direction that is only there for a conversion is left out. If a call or a return gets to see it,
  the output sets it (`Lifter.hides_control`).
- A control word that `fldcw` loads from a place on the stack which is no variable is the one that the same block
  stored there (`Lifter.stored_before`). An `fldcw` without a model stops the program, so behind it the word
  counts as the one that the function started with. Otherwise one that was only set for a conversion would
  spread to all the code that comes after.
- `abi.Convention` says how the machines differ: registers, what calls keep, where arguments go. Code
  that asks for the machine itself is rare outside `src/lift/arm64/`, `src/arch/arm64/` and `src/cfg/arm64`.
- `ldxr` and `stxr` have no counterpart in C. `stxr` is a compare-and-swap with the value that the last
  `ldxr` loaded, which differs only if another thread changes the value and then puts it back.
- On x86-64, `al` is the number of vector registers that a call uses, if the callee takes a list or has no prototype where
  it is called. If the code sets it to more than zero and nobody knows the callee (`ir.Call.vectors`), that many numbers
  are arguments, also if the function did not touch them, and through a pointer the type ends in `...`, so that the
  compiler sets `al` again. Zero says nothing: GCC also clears `eax` after it has stored the stack guard. Neither does a
  value that was popped, which is a short way to move the stack pointer.
- On Windows x64, one place is a register for a word or one for a number, not both. Which one a callee without a prototype
  takes shows when the function is complete (`World.choose_places`): what was set right before the call, or a number that
  was made for this call alone (`is_number_for`): every way from where it was made comes to the call, nothing else uses it,
  not even what looks unneeded, and it is not in one of these registers at a call of a function that is known, since that
  can hand a number on without showing it. Otherwise it can be left over, so then it is the word, with a note. If both have the same bits, that is for a list, whose
  callee looks at the word. A function that calculates with what it was given in one of the two has no other parameter in
  that place. That it reaches the end shows nothing: on a way without a call, `xmm0` still has what the function was given.
- On ARM64, a vector register is a number, the lower half of one with 128 bits, or eight bytes. It
  counts as a whole one if a function made both halves or uses both, not if it passes them on:
  functions that call each other in circles would convince each other. Storing one lane of a repeated
  constant explains the write even if the store now shows only the smaller constant. For reading, this
  does not leave a `double` result unless a caller needs it or a separate write reaches a return.
  Widening lanes and then shifting out their high bits can discard all the gaps between byte loads.
  At a loop callback, a packed integer value already read on the incoming edge and clobbered by
  the callback itself does not by itself show that the callback needs a row of vector arguments.
  Similarly, a computed number used in a comparison or conversion need not be a result. For reading,
  check the other exits for both the untouched input and a call clobber. A guessed callback argument
  alone cannot confirm the result. A real reader, a separate setup or an unseen caller still counts.
- Units for i386 begin with a pragma for the arithmetic of SSE, whatever the original used. What the x87 unit calculated is
  written as `long double`, and all other numbers have the precision of their type. With its defaults, `gcc -m32` would
  calculate those with 64 bits, and the last bits would differ. Clang ignores the pragma and needs `-msse2`.
- ARM64 units need `-fsigned-char -ffp-contract=off`, which their first lines say, too.
- Coprocessor 1 of MIPS32 has 32 registers of 32 bits under O32. A number of 64 bits is in an even one and the
  next, so the pair is one variable, as a `d` register of 32-bit ARM is (`Lifter.d`, `Lifter.s`). That also fits code
  for any size of register (`-mfpxx`), which reaches the upper half with `mthc1` or through memory. Code for
  registers of 64 bits (`-mfp64`, as `.MIPS.abiflags` says) uses the odd ones on their own, and has no model. Nothing
  shows that in a function which only hands on a number, so there is a message for the whole file (`elf.has_other_floats`).
- Under O32 the first two arguments are in `$f12` and `$f14` if they are numbers, and stand for the words that they
  would take in `a0` to `a3`. So a signature lists them first, and the general registers count from the word after
  them (`Taken.leads`, `number_places`). A call without a prototype cannot pass both `$f12` and `a0`: what the block
  has set decides, then what the function computed, then what it was called with (`o32_guess_numbers`). If a block
  sets `$f12` and the callee is not known to take it, a note says so, and also if the function has made what is in both,
  in other blocks. In a program without `.MIPS.abiflags`, as older linkers make it, arithmetic of coprocessor 1 anywhere
  in the code decides (`Image.keeps_floats_in_pairs`).
- The second number, in `$f2`, only comes back with a `_Complex`. GCC and Clang return a structure in memory under O32, even one
  with a single `double`, so `unit` cannot use one for it. After a call of such a function `$f2` still has the second
  part, and `z += 1` is the same code as `creal(z) + 1`. That counts as one number, with a note unless a caller in the file shows more
  (`World.hands_on`, `World.finish`).
- What a function of another library returns only shows in its callers. One that hands it on cannot tell a word from
  a number, so it is worth nothing against one that calculates with a number, and is analyzed again when there is one
  (`World.is_number_import`). Not on x86-64, where both can come back.
- C passes a `float` as a `double` if there is no prototype. So a call with a `float` for a function that nothing is known about
  goes through a pointer whose type says so.
- Code for MIPS that can be anywhere calls everything through a register, so whether a call comes back only shows once it is lifted. Then the function is
  lifted again with `Hints.endings`. A `switch` whose cases show up after that can set the pointer to something else, so each round checks them
  (`drop_endings`). Behind a call, the global pointer counts as unchanged (`Lifter.mips_invoke`): GCC puts the calls that never come back
  in a row, and without it each would only have a name once the one before it ends its block. Without optimization, the
  global pointer is loaded from the stack before each use. Nothing but the function itself may change that place, so
  all loads find it (`Lifter.restore_global_pointer`). Where a call goes can show only then, so the function is lifted once more
  with the names of its callees (`World.find_late_calls`), or the call would only pass what is in registers.
- Under O32 a result is in `v0` or in `$f0`, never in both. Clang leaves the global pointer or an unused zero in `v0`, so
  if a function has written both for nobody, the later one counts (`Lifter.float_lead`).
- What an instruction without a model reads is a parameter on MIPS, too (`Lifted.unmodelled`). Otherwise callers would
  drop the argument, and nothing there would say so. System calls are left out: how many arguments they have depends on the
  number, so callers of functions such as `munmap` in a static program still drop them. On ARM64 the general registers
  that such an instruction reads are in `arm64.Insn.read`, whole or by half, for every class that can come without a
  model: what it stores or hands over, and the address that it works at. `Lifter.arm64_unmodelled` counts them as read
  (`ir.Func.consumed`), so each is a parameter of that width, and a result that goes there is used. A new class without
  a model needs a row there. `sp` is never among them. `arm32.Insn.read` and `Lifter.arm32_unmodelled` do the same for
  A32 and T32, with whole registers: what goes to a coprocessor, to the status or to a vector, and the address of what
  a coprocessor or the floating-point unit loads or stores.
- `lwl` and `lwr`, or `swl` and `swr`, are one word at any address. The second can be anywhere later in the block if
  nothing in between uses the register or changes memory (`mips_partner`). `unit` reads and writes four bytes there,
  because a C compiler takes the address of a word for a multiple of four. Output for reading shows the word.
- Nodes that nothing needs become 0, so nothing may find them by their old content (`Func.forget`).
- Code adds numbers near the ends of the 64-bit range to addresses, for example to check a length. The offset of a `.Frame`
  always is a place that can be on the stack (`ir.is_near`): `Func.frame_after` makes a sum of any other, and whoever adds up
  constants along the way to a place leaves it out if the total is not near. An index can lead back from such a sum
  (`buf[k - (1 << 62)]`), to an object that the number may have the way to in it. So everything on the stack is in reach of it,
  and the local variables stay one array (`Func.leads_away`).
- `Func.optional` gives each block its own node for an instruction that not every processor has. One node for two blocks
  would get a variable in front of the test that asks for the processor.
- Walks over expressions have to visit each node once. They are graphs, and grow exponentially when
  read as trees. They are also deep: a hash is one chain of operations over all that it reads. `src/emit/variables/plan` gives a value
  with `DEEPEST` operations around it a variable, but a row of `&&` and `||` stays one expression however long it is,
  because what its tests load or call has no other place. `Printer.tests` writes it without calling itself.
- How deep code is inside of other code grows with the length of a function, too: each early `return` puts the rest
  into one more `if` until `Builder.shape` is done, and thousands of blocks are nothing special for a generated lexer. So
  `Builder.place`, `shape`, `Printer.statements` and `World.meaningful_bits` have lists of what is left to do instead of
  calling themselves. What does call itself goes only as deep as the C that comes out.
- Instructions are recognized by their name, except those with an EVEX prefix: masks, rounding and
  512 bits do not show in the name, so `Lifter.insn` turns them away first. AVX-512 is decoded but
  has no model, because neither this CPU nor QEMU can run it to check one.
- Where objdump prints bytes that the manuals call no instruction, the decoders go by the manuals. A VEX, EVEX
  or XOP prefix after `lock`, 66, F2, F3 or REX is none, and neither is one that names a second register
  for an instruction without one. With 64 bits, the prefixes for `cs`, `ds`, `es` and `ss` do nothing, so one
  of them after `fs` or `gs` leaves that in place.
- A vector instruction with a VEX or EVEX prefix that the maps have no row for is stepped over as `(vector)`:
  the next extension should cost one instruction without a model, not the rest of the function. Among
  bytes that are no code this takes many for an instruction, which objdump calls `(bad)`. XOP gets no
  new instructions, so there an unknown one is not decoded.
- An instruction must not have the name of another one that does something else, since most of the program goes by names.
  So the forms that APX adds are called `{ndd} add`, `{nf} add` or `{evex} add` in the tables, and a far call `{far} call`, and the
  printer drops what objdump does not show. The 16 registers of APX have no variables: whoever reads one gets `UNDEFINED`.
- After an instruction without a model, nothing that it can have written keeps its old value. What the operands do not
  show of that is in `src/arch/x86/effects` (`implied_registers`, `writes_through`) and `Insn.writes_through` for ARM, so a new row
  in the tables for an instruction that writes a register or memory it does not name needs an entry there. On the stack,
  `Lifter.may_write` puts `ir.Op.Unknown` in a variable. `Undef` would be wrong there: everything takes that for a
  register that nobody set, so results lose their upper half and calls their arguments. Registers that it names as its
  result, or that hold its answer (`x86.answers`), get the same with the width of the operand. All that it only may change
  gets `Undef`: a call for a hypervisor or an instruction that nobody knows would pass every register on to the next call.
  On ARM64, `hvc` and `smc` answer in `x0` to `x3`, so all four are results and none keeps what a call before it left.
  `x4` to `x17` keep their values, which the convention promises since version 1.1 unless a function answers there
  too. Such an answer shows what went in. On 32-bit ARM they answer in `r0` to `r3`, and an `svc` without a model in
  `r0` (`arm32.Insn.answers`). A C library that has no system below it asks a debugger, in one of the five ways that
  Arm's rules for semihosting name (`arm32.Insn.asks_debugger`): `svc 0x123456` and `hlt 0xf000` in A32, and
  `svc 0xab`, `hlt 0x3c` and, on a Cortex-M, `bkpt 0xab` in T32. Each takes the number of the request in `r0` and what
  goes with it in `r1`, answers in `r0`, and may change `r1`, which holds `Undef` afterwards. The program goes on
  behind each, also behind the two that are breakpoints and would end the code with any other number.
  An unknown result stays in a contiguous list, but is not evidence for extending it across a missing word.
  In `fragments`, the comment behind `UNDEFINED` says which instruction it was (`Node.made_by`). What it reads from a
  variable is in `ir.Func.consumed` and counts as used until `emit.prepare` has settled what the function takes:
  otherwise parameters and results that only such an instruction gets would be missing, or narrower than what it gets.
  It goes before the loops are put back the way the source has them, since a register that only such an instruction
  moves along is no variable of the output and must not decide how a loop is written. An analysis that goes
  through statements for the uses of a value has to look there as well. `x86.reads_first` has the instructions that read
  what they write. The registers that it names count in the same way (`Lifter.note_registers`): every register operand
  that it does not only write (`x86.reads_operand`), and base and index of an address, unless the register holds an
  address on the stack whichever way the program came (`ir.Func.is_surely_on_stack`). At the start of a loop that shows
  only when the other ways into it are known, so `Lifter.count_open_reads` decides at the end. The registers that it
  reads without naming them are in `x86.implied_reads`, with the number of bytes: the three of `wrmsr`, the mask of
  `xsave`, all four of `cmpxchg8b`, the count of a repeated instruction. Only what it reads whatever it is used for is
  there. Where a number in `eax` says what is asked for (`encls`, `enclu`, `enclv`, `getsec`, `pconfig`), it also
  reads what the request with that number takes of `rbx`, `rcx` and `rdx` (`x86.request_reads`, from Intel's manual of
  December 2023, which agrees with `sgxintrin.h` of GCC and with `encls.h` of Linux, and EVERIFYREPORT2 from the
  one call in Intel's SDK), if the number is a constant there (`Lifter.unnamed_reads`). A register that the request
  takes and the function has not set then comes from the
  caller, which on i386 makes a parameter in a register. Where the number is not known, or no request has it, any
  request can be meant: then the three count that the function has put something into, and those that pass an
  argument. So an untouched `rbx` is no input of such a function, and on i386 none of the three is. An argument on
  the stack that nothing else in the function looks at has no variable, so
  loads of it stand for the read, one for each word of what the instruction reads. If such an instruction reads an
  address on the stack, its result can be that address, so what it leads to stays in memory (`Lifter.let_out`).
  Vector registers count with the number of bytes that the instruction takes from each (`x86.vector_read`): every one
  that it does not write, and the one that it writes if it is from before AVX, adds to what is there, or has a mask
  that leaves places as they were. A register combined with itself so that nothing of it is left, as in
  `vpxorq zmm0, zmm0, zmm0`, is not read, and the zeros or ones that come out are the one result that is known
  (`x86.same_result`): assembly clears registers that way, and a cleared register is no result. Any other register
  that it names as its result gets `Unknown` like a general one. With `Undef`, a function that ended in such an
  instruction returned nothing, or what another register happened to hold. So what such an instruction leaves in
  `xmm0` or `xmm1` is judged like what one with a model leaves there, also where it is only left over. An instruction
  for a single number reads that number alone, and writes it alone, with `Lifter.set_scalar` as one with a model. What
  is above the number in the result comes as it is from where the instruction takes it, or is cleared: by a load, and
  by AMD's products with four operands (`x86.above_number`). What only comes from there is not read, so the register
  behind the result of `vcvtusi2sd` is a parameter only if the function goes on to use what was above. A number of 16
  bits counts as one of 32, since no result is that small: the 16 bits above it are written with it, and read where
  they come from. A `zmm` register makes the function follow the upper halves of the `ymm` registers
  (`Survey.is_wide`), so the notes about them also say what no parameter and no result shows of 64 bytes. For reading,
  a function that nothing calls and that ends in such an instruction for whole registers returns the lower half as a
  `double`, as after `addps`: nothing says that what is above is a vector. `unit` returns the register.
  On ARM64, `arm64.Insn.read_vectors` has the vector registers that such an instruction reads, with the number of bytes
  from the lowest one: its operands, the register for its result if a product is added to what is there (all but
  `fcadd`), what a store puts into memory, and of an operand by lane only the lanes that it names with what is below
  them. Less than the lower half counts as a number of 8, 16 or 32 bits if it is as long as one, and else as that
  half (`Lifter.note_vector`): three lanes of 16 bits are no `float`. What it leaves in the register that it writes is
  in `arm64.Insn.left_in_vector`: a number or half a register with zeros above, a whole register, or one half next to
  the other as it was (`bfcvtn2`, `ldap1`), each as after an instruction with a model. Where all registers are listed
  (`smstart`), they get `Undef`. Both functions only have rows for what has no model. Those are found by decompiling
  one function for every word of a group with fixed registers: vectors and numbers, loads and stores, SVE and SME.
  On 32-bit ARM, no instruction on vectors has a model, and `arm32.Insn.read_vectors` has the `d` registers that each
  reads, whole, since any of them makes the function follow whole registers (`Insn.halves_used`): its operands, a `q`
  register as two, of an operand by lane the register with the lane, the tables of `vtbl`, what a store puts into
  memory, and the register for its result where the instruction adds to it (`vmla`, `vsra`, `vpadal`), chooses bits of
  it (`vbsl`, `vsli`), goes on with it (`aese`, the hashes), fills one lane of it (`vld1` of a lane, `vmov` from a
  general register) or exchanges it (`vswp`, `vzip`). `veor` and an integer `vsub` of a register with itself read
  nothing. Such a read also ends the trail of a register for numbers (`Lifter.note_access`), so a vector that the
  function goes on to use itself is not left for its caller. What such an instruction writes has something in it
  afterwards that nobody knows (`Unknown`), as on x86 and ARM64, and zeros where it clears a register with itself
  (`Insn.clears_vector`). So a function that makes a vector returns it, as up to four `double`, and a call through a
  pointer gets one that the function has made for nothing else (`is_made_for_calls`). What reads a part of something
  unknown reads that value, but the part is a node of its own (`Func.push_parts`), which `use_of` follows: else a sum
  whose word goes to a general register would look made for the next call. All this waited for the
  registers below: with a result and nothing kept, a helper of assembly that leaves a vector and `r0` to `r3` to its
  callers could only return one of the two. None of them changes the flags, which stay, and each
  writes the general registers in `Insn.written` and no other. So a function whose only instructions without a model
  are of this kind says which registers it leaves alone (`kept_scratch`), although `lifted_whole` is false for it:
  the general ones that nothing writes, here with `r0` and `r1`, and the vector registers that still have their input
  at every exit, since what such an instruction writes is gone from the register. Helpers of assembly leave `r0` to
  `r3`, `ip` and the vectors with their constants to their callers, which would otherwise take what is there after
  the call for results that the helper does not have, and pass parameters on to it that it never reads. GCC relies
  on the same for a function of the same file that it does not export. The rows were checked against the text of
  every instruction in the three groups of encodings, and against Capstone where it lists operands. A load or store
  on vectors leaves the register with its address moved on by what it has transferred, or by what the register
  that it names holds, and one for a coprocessor by the offset that it names, up or down (`arm32.Insn.moved_by`,
  `Lifter.arm32_moved_on`). An address that nobody knows stays one, and so does one that moves by a step that nobody
  knows. Where a coprocessor adds its offset first, the access is that far from the register (`Insn.reaches`): that
  is what it may have written, and where it is when the question is whether it is in the stack of the caller.
  Moving the address comes along with the access, so it is nothing that the function has put there for its caller
  (`Lifter.written`), and for reading it is no result while it is in the register that the access left it in
  (`Lifter.advanced`). The sum has a node of its own for that: the same sum by an instruction is a result, and so is
  the moved address once the function puts it into another register. A unit returns it, since a caller can go on
  with it. What such an access goes on from in a register was put there for it (`Lifter.moved_from`). The sums that
  the accesses make of it look like a loop that adds up numbers, which only a result explains, and are none: so they
  do not show that it was computed for a return. Where the step gives back what an instruction has taken off before,
  the register holds what was there before that, and that keeps its node: a copy of the variable of a loop would be
  a second variable. A load or store
  on vectors in the stack of the caller leaves an address that nobody knows, in the lifter and in the pass over the
  stack before it (`step_arm32`, `arm32_forget_walks`): helpers written by hand walk over what their caller has put
  there, and a pointer that moves on among the arguments is what a list of variable arguments looks like. With the
  address known, those helpers would be functions with such a list, and their callers would lose the arguments in
  registers that they really pass. The instructions of the floating-point unit that have no model work on `s` and
  `d` registers one by one:
  numbers of 16 bits, `vmaxnm` and `vminnm`, conversions to and from halves, `vjcvt`. `arm32.Insn.read_numbers` has
  what each reads, as long as the instruction takes it, with the register for its result where a product is added to
  it, where it is compared or converted in place, and where a half goes next to the other half of it
  (`vcvtb.f16.f32`, `vins`). `Insn.written_number` has the one register for its result, which holds `Unknown`
  afterwards, while the other half of a `d` register stays. None of them changes the flags of the processor. A
  comparison leaves its answer in the status of the unit, which holds nothing known after one without a model: else
  `vmrs` would fetch the answer of a comparison before it. A function with such instructions says which registers it
  leaves alone as one with instructions on vectors does (`kept_scratch`), by halves where it only uses halves of a
  register: GCC keeps an address in `r0` across a call of `fminf(fmaxf(x, lo), hi)` in the same file, and the caller
  would take it for a result of that function otherwise.
- A return from an exception on 32-bit ARM has no model: `rfe`, `eret`, and what writes `pc` and sets the flags, as
  `subs pc, lr, #4` and `movs pc, lr`. Its block ends as before, mostly with a return, and the text of the instruction
  comes before that (`Lifter.arm32_jump`). It says what C cannot: the status of before the exception comes back with
  the address, and the code goes on where the exception came in, not at a caller. So `unit` stops there and does not
  return. `rfe` reads the register with the address of what it loads. U-Boot changes the mode with
  `mov lr, pc; movs pc, lr` and goes on behind it, which is a jump with the same text.
- On x86, a call that puts a register in the place of its return address and returns is a jump through that register.
  `src/cfg/thunks` follows this also at calls and jumps to such code, and when the return itself goes through a jump.
  Clang jumps there on a condition, too. Then the first instruction of the thunk becomes a part of the function.
  Dropping the address instead is a return, or a jump to what was pushed just before. A plain `jmp` through an argument
  register still calls a parameter unless a symbol names the register's thunk. Only a `ret` named `__x86_return_thunk`
  counts as a return at a jump to an otherwise empty function.
- A call into a function's own middle can be the way that the function returns: with `-mfunction-return=thunk-inline`, or
  in code that switches stacks. It can also be a call or jump through a pointer (`-mindirect-branch=thunk-inline`), or only ask for
  the address behind it. `src/lift/jumps/inside` follows such code with the return addresses that are on the stack. A caller loses
  the code behind a call that is wrongly taken to never return, so where the way gets lost, a function without a return
  returns, with a note. In one that has a return, most of these places are ordinary functions, so there it only counts if
  nothing behind the call leads out of the function and the stack pointer is known. It is not after a loop that pushes: a
  walk that tries all numbers of rounds finds one that fits, and ordinary code that prints a number seems to leave the
  function. The code stays as it is, and callers trust no register of the function. In a file that does not say how long
  functions are, the place looks like the start of the next one, so what counts is which piece has the call. One thing can
  still go wrong, with a note too many: the place calls a function that never returns, and that one is analyzed first
  because it leads back.
- Of SVE and SME, ARM64 decodes what code needs that computes with no vector (`arm64.Class.Scalable`: `cntd`,
  `rdvl`, `addvl`, `smstart`, `smstop`, and `ldr` and `str` of a row of `za` or of a whole `z`, `p` or `zt0`
  register), because code without vectors has those too, as the unwinder in libgcc or a kernel that saves what a
  thread has. They have no model, so each prints as `UNMODELLED` where it is. Nothing says how long such a register
  is, so a store below its base can be anywhere under that (`arm64.Insn.whole_offset`).
- C cannot switch stacks. Where Cortex-M code copies an incoming pointer to `sp` and then reloads all of
  `r4` to `r11` from another one, `src/lift/arm32/context` has the new registers written to `cortex_m_sp`,
  `cortex_m_lr` and `cortex_m_r[0..12]`, and leaves the C frame alone. Any other such move of `sp` keeps
  its note.
- On Cortex-M, what a `push` stores from `r0` to `r3` along with the return address is room on the stack, not
  an argument. GCC and Clang name those registers to align the stack or to reserve some of it, and store
  arguments with separate instructions. The value only counts if the function computed it for nothing else,
  or if callers set the register and nothing else explains the room. While calls are guessed, something
  undefined stands for the rest (`Lifter.reserve`). Loads still find the register.
- A Cortex-M processor enters the handlers of exceptions and interrupts through its vector table, with no
  arguments and for no result. `src/image/elf/vectors` reads the table at the start of a section that is in the
  file, whatever it is called, and up to its end, or at the start of a segment where no such section begins: a
  word for the stack that is neither code nor in memory which is only read (it can be odd, the processor drops
  the two lowest bits, but something has to be left), the reset handler, and then words that are zero or an odd
  address of code, at least 16 in all, with the slots for NMI and HardFault filled and zero in 8, 9, 10 and 13,
  which ARM keeps for later. So the tables of ChibiOS and NuttX, which have a handler there, are not read. Slot 7
  can hold anything, as the checksum that tools for NXP processors write. `Image.vectors` has what the slots lead
  to, without the one for a supervisor call: code sets registers for that on purpose. Nothing is declared from
  them. Text to read asks `World.is_vectored` where inference decides:
  each place with the address is a slot, no other function has a `b` or `bl` there, nothing declares the
  function, it is not `main`, and no caller is known at that moment, whatever leads there (a call, a jump, code
  that runs into it, an address that code loads from the table). Then a register that the code only hands on is
  no parameter (`shown_parameters` is 0), so a call through a pointer passes nothing that nobody set, and the
  result is void, also if a value or what a call left is still in `r0`. It stays a result if it is the only use
  of something that the function loaded from memory (`World.returns_for_nobody`): reading from a device can do
  something, and without a result the text would not read it. What the code really reads, in a register or in
  what the processor pushed, stays a parameter as for any other function. The first caller that turns up has the
  function analyzed again (`World.add_caller`); if that caller sets and uses nothing, fewer guessed parameters
  can remain than without the table, with the usual note. A unit never asks: it keeps every register that the
  code hands on or leaves. Code gets to such a handler without a mention of its address: it runs into it from
  the function before, or loads what the slot holds and goes there, and it can make the address of the slot in
  any way (a word, `mov.w` with a displacement, `movw`, a word in other data). Only lifting a function shows
  that. So if somebody asks for single functions and one of them is still such a handler when the first
  learning has settled, `World.ask_who_enters` has every function that is not analyzed yet looked at, the rare
  paths of functions among them, as limited witnesses of their own kind (`Scheduler.entry_witnesses`): they
  only count for these handlers (`Scheduler.entered`) and for each other (`World.has_a_say`), because the same
  ways lead to any other function, and nobody has asked who gets to those. `World.find_callers` is as it is
  without a table. The step comes after the other questions of `World.learn_using`, which pick a few callers
  among the functions that are not analyzed: it leaves none, and its witnesses answer nothing else, so a
  question after it would find nobody. No input is known where an earlier place changes any text, and no test
  has that. It does not touch `asked`, so the number of questions that `World.ask_about_seconds` may ask
  stays as it was. A handler that a chosen function already enters is not asked about: it has a caller, so it
  gets what any function gets if somebody asks for it and for some of its callers, with or without a table,
  and can have fewer parameters than in the whole file, with the usual note. All functions are analyzed after
  the step, so a witness
  that this step adds knows what it was called with, and does not take the registers that it only hands on
  for leftovers (`World.has_unseen_callers`); a witness that was there before stays as it was for the
  function that it was looked at for. The handler has the parameters and the calls that the whole file
  has for it; types of variables and of other functions can still differ, as for any function that is asked
  for alone, and what it returns can be wider where only another function's callers show how wide that is:
  the witnesses say nothing about a function that the handler calls. The witnesses are forgotten when the
  learning is done, but not what they told each other. So if the same `World` learns again, a function among
  them that somebody asks for then has the registers that the others showed it to get, where a new `World`
  has a note. `bloodcomp ir FILE h1 h2` learns once for each function it names (`src/project/ssa`), and has
  the rest of the file analyzed again for each one that is still such a handler.
  Two things still get from these witnesses to other functions, and no input shows either: what one
  of them writes to a slot of the linker's table counts for everybody (so `World.slots_in_doubt` says nothing
  on this path), and a witness that `World.find_callers` found is analyzed again when one that it calls turns
  out to have a signature. That costs about what the whole file costs, and nothing for a selection without
  such a handler. Nothing watches a run for single functions, so a function that ends the program while it is
  analyzed ends such a query, too, where the whole file leaves it out with a notice. FreeRTOS compares the
  slots for SVC and PendSV with its handlers, so the address of those two is elsewhere, too, and they stay as
  they were. The table adds no functions.
- AAPCS32 has all arguments without a name in one array, so `src/lift/calls/register_save` recognizes a variadic function
  by where that is and not by its prologue: the function saves the other registers right below the arguments
  on the stack, and takes the address of the first one. A structure that arrives in registers and on the
  stack looks the same and works the same. The end of a local array can be there, too, but loops only
  compare with that or walk down from it.
- Before a value of 64 bits, `va_arg` for 32-bit ARM and MIPS rounds its pointer up, as `(p + 7) & ~7`. The 7 is no way to the
  first object (`start_at_objects`), so the list starts at `p`, and with `(p + 15) & ~7` at `p + 8`. Output that rounds an address on the
  stack needs memory that is as aligned as the stack was (`Lifter.rounds_address`, `masks_stack`). If all of its values have 64 bits and it would start in `r1`
  or `r3`, that register is a hole (`skips_first_word`, `Signature.ignored`), and calls show it as `UNDEFINED`.
- What a function reads from its list before a loop looks like a parameter with a name once its variables are out of memory. In output
  that leaves them in memory, the list has to start where they lead to there, which only the first form of the function shows
  (`written_list` in `World.lift`). The other form still knows more about which registers nobody reads (`Lifted.before_list`).
  That form has the address of any parameter in memory, so a list there has to be walked on in its variable, as `va_arg` does, and nothing
  from there on may be used by itself. The signature keeps how many words the function reads before the loop (`Signature.reads`), as the least
  that a call passes. When it is printed, the signature says where the list starts, and what saved a register before that stays.
  On 32-bit ARM, nothing may be done with a number from `d0` to `d7` either, also if it is only stored or handed on (`gets_numbers`).
- Clang at `-O0` stores through a copy of the stack pointer what a call gets on the stack, and keeps that copy in a place that it never reads. `stack_uses` leaves that
  store out only if the address is exactly where the words for a call begin and the place is above it: a call that has such words cannot get their own address as an argument, but any other address in an unread place may be one.
- A structure by value on 32-bit ARM can start in registers and go on on the stack. The function stores those registers right below, and
  goes through both (`continues_registers`). How many words there are only shows in the calls and in loops that end at a fixed address
  (`words_to_end`); otherwise there is a note. In C, that takes an array with a copy of all of them. In a unit, a private i386 function
  can use a copy too: nothing in C keeps parameters next to each other. A visible call cannot limit the copy for an export or callback.
  What looks like a structure there can be a `va_list` that another caller makes longer. Registers chosen by the compiler for i386
  have no place in the row.
- On i386, MIPS32 and Windows x64, all arguments are in a row as well (`Convention.is_in_a_row`), but the address of one
  can also be that of a parameter, as in `f(int a, int b) { g(&b); }`, and on i386 no prologue tells them apart. It counts
  as a list if the function goes through it in a loop or stores the address, if callers pass more words than it uses by
  themselves, if it saves registers that it has no other use for (`find_variadic_in_a_row`), or if a callee wants a list
  there: the last argument of `vfprintf` and its relatives, by name, or a parameter that goes on to one (`Signature.list`).
- Clang can count such a list from the last parameter with a name, as `&n + i * 4` with `i` from 1. `count_from_zero` moves
  the index before anything looks for the start of the list. The address alone would belong to the wrong argument.
- On Windows x64, the words on the stack that a call gets belong to its callee, which may write to them. No compiler relies on
  them afterwards: GCC 13 and Clang 14, 16, 17 and 18 store each word again for the next call, also the same one, in all 224 builds
  of a test for just that, and so does Microsoft's in 1,405 calls of Python 3.12 and SQLite. So what a call got is no
  argument of the next one (`Lifter.is_left_for`). But not every call gets what is there: GCC stores the last argument first, and
  can call functions of its library before it stores the others, also through a pointer. A call only takes words from the
  first place on, up to one that has not been stored, and none if the block did not set all registers for it
  (`World.most_taken`).
- What `pop` takes off the stack on i386 is gone (`Lifter.forget`). `call next; next: pop %ebx` would otherwise leave the address
  of the code where the next call looks for its arguments.
- Clang does not set the register of a parameter that the callee does not look at. So a leftover there does not end what
  the callers show (`World.note_arguments`), if they set a later one. That one has to be for the call: GCC knows which
  registers a function in the same file leaves alone, and keeps its own values there. If the caller reads such a register again
  before it writes it, it says nothing (`ir.Call.keeps`).
- It does not set its place on the stack either, and an argument of an earlier call can still be there. So the bits of
  `Signature.ignored` go on after the registers with the words on the stack, and `Lifter.is_leftover` passes 0 for such a word if
  nothing was stored there for the call. A load would take the store away from the earlier call. A word counts as
  used if some pointer of the callee can lead there (`stack_uses`), also by an index. Under O32, the bits count from the first word behind the
  numbers in registers of their own (`Taken.leading`).
- A function that only jumps to one with a list hands on the stack it was called with, and nothing in it shows how much. So
  `src/lift/calls/list_reads.blood` goes through the callee with the numbers that the jump leaves in the registers and counts what it
  reads above the stack pointer. Numbers count as known only if nothing else can change them: constants, constant memory, and
  what the callee itself stored where nobody else has the address. For anything else it goes both ways, and what it has seen
  until it gives up is never the answer. Then a constant text for the last named argument bounds the list, unless more was
  read than that allows and nothing there looks for `%`. If there is no such text either, the function gets a note.
- Where a function hands on its last named argument together with that list, the former counts as a format, but only if the
  function that gets them can read one (`World.reads_format`): it compares a character with `%` or has one looked for, or it
  hands both on to one that does. Any text can have a percent sign, as in `sumall("100% sure", a, b, 0)`. In output for reading, it then says what each call passes, also if its text only shows in the
  finished function (`World.find_late_calls`). A conversion that only the program knows, such as `%z` in SQLite, leaves a
  guess: nothing says how many words it takes. So such calls can still show words that are no arguments.
- Such a function prints or scans (`abi.Reader`). The name of the library's function says which, and else what the reader
  does: only one that scans calls `ungetc` or stores where the words of the list point (`way_of_reading`). If that shows
  nothing, the format or the arguments of the call can (`Lifter.tell_format`), and what is left gets a note.
- What a call left in a register is no result if it only fills the stack before another call for i386, or the rest of a
  register of which a part is new (`World.is_used_here`).
- Under AAPCS32, a number of 64 bits starts at an even register or word, and the one before that may never be
  set. The arguments of a call only go on after it if the code stored more for this very call
  (`Outgoing.stored`), because what earlier calls got is still on the stack.
- `src/emit/statements/tree` only removes a `goto` when every path still runs the same statements. It duplicates a
  tail only if that returns a name or a constant. Conditions and selects made after planning use
  `Func.fresh`, because an interned node may already be a variable that is assigned later.
- Optimized code has jumps that its source does not have, because the compiler keeps code once that the source has
  in several places. For `decompile` and `fragments`, `src/emit/statements/tails` writes such code twice again, after Basque and
  others, "Ahoy SAILR!" (2024): what follows an `if` goes into both its branches if a jump from inside leads past
  it, and what stands between a label and the end of the function goes where the jumps to the label are, if only
  jumps lead there. A copy has at most four statements, no label, loop, `switch`, `?:`, `&&` or `||`, and all
  copies for one label add at most twelve. Whether the source had the code twice or a `goto` of its own cannot be
  seen. Where the code before a label runs into it, the source mostly has that code once as well (18 of 21 such
  places in DecBench's sample, counted by the returns of the source's graph), so those jumps stay.
  `unit` and code without optimization (`Func.is_plain`) keep their jumps.
  Where a path knows the numbers in its variables, the compiler also lets it jump past what would assign them again, and past
  tests whose outcome is known (jump threading). `src/emit/statements/threads` runs those statements with the known numbers. If no
  variable changes, the jump can end before them, which is mostly the end of an `if`.
- A row of checks that each go to one exit is a tree of `if`s and `else`s without a jump, a level deeper with each check. Where
  more than six levels have code of their own, `src/emit/statements/depth` writes them one below the other, and the shorter branch ends
  in a jump: `continue`, `break` or `return` if one of them does the same, and else `goto`. One function in a hundred of Lua,
  zlib and SQLite is deeper than six in its source.
- A jump table starts at 0, so a compiler subtracts the smallest case first. Where several paths do that before they get to
  the `switch`, as in front of a loop and at its end, `src/ir/labels` lets the paths bring the number itself and adds the constant
  to the cases, in the width of the sum. Only if nothing else needs the sum, or there would be two variables.
- On ARM64 the first argument arrives in the register for results, so `return a` and no result can be the same
  code. `unit` then returns the argument, but only if no number can be the result: one in `v0` may have
  another use as well. A constant that also fills the upper half of `v0` is part of a vector, not a number.
- `src/ir/memory` versions all of memory at once: every store, call and unmodelled instruction makes a version.
  It is a side table that any change to blocks, statements or nodes makes wrong. `src/ir/alias` compares byte
  ranges, and `src/ir/clobber` finds the last version that can have changed what a load reads. `bloodcomp ir`
  shows both (`; m3 from m1`), and prints `! memory:` where the table fails its own check.
- That a load finds the same value elsewhere is not enough to move it: another thread or a device can see
  the order. `src/emit/variables/plan` moves loads only past stores where one of the two is the function's own stack,
  and past calls that write nothing (`src/lift/inference/effects`). It never merges loads, because reading shared
  memory twice can be a bug that has to show. `src/emit/variables/forward` replaces loads from the own stack by a
  number or a parameter that was stored there. None of this applies to `unit` (`Func.keeps_order`).
- Readable output (`decompile`, `fragments`) may guess where `unit` may not: `src/emit/statements/loops` moves the test of a turned
  loop back to its start and counts what walks along an array, or counts the rounds next to a pointer that the loop keeps
  (`count_first`: only if that test can go to the top, never from an end that the loop computes, and with a count as wide as an
  address only if the loop reads or writes through the pointer), `src/lift/inference/endings` finds results that are only left
  over, `src/emit/types/arguments` finds parameters that are only an `int` or a `bool`, and `src/emit/variables/objects` splits the stack
  into variables. All of this is off if `World.is_exact`.
- A pointer is declared by all the loads and stores of its variable together (`element_of` in `src/emit/types/types`), and a phi
  shares its variable with what flows into it (`Plan.share_variables`). A compiler that reads several numbers of an array
  at a time often moves the register of the parameter itself along. So what a function was given, with all that shares
  its variable by then, stays apart from a pointer that has gone on from it where the first has elements of one size by
  its own accesses, of more than a byte, and the second takes several of them at a time (`loses_element`): one variable
  for both is a pointer to bytes, in the signature as well, and whether the two were apart used to depend on whether the
  loop still needed the parameter for its test. Gone on means that the pointer can be a sum that counts from either of
  the two, looking through every phi and `?:` (`walks_on`), at no more than 64 values. The sum adds a constant, also
  one below 0, or an index: a step that has a variable of its own (`p += stride`, `p -= stride`) is not seen, nor is
  a start that is itself a sum with a variable of its own (`q = p + n; p = q + 16`), and such a pointer shares the
  variable as before. Two addresses that only meet stay one variable: CPython counts the uses of an object up in
  4 bytes through the parameter and down in 8 through whatever the function ends up with. So do anything narrower in
  the loop, bytes in front of it, no access at the start or by an index, and two sizes on either side, as the fields of
  a record have. `spread_word` in `tests/fixtures/calls.c` is the case, in ARM64 code whose loop counts its rounds.
- Readable output leaves out casts that C makes unnecessary. Arithmetic below `int` keeps the bits above
  its type until a store, a comparison or a wider use cuts them (`Expr.over`), and an argument is not cast to the type
  that the declaration of the callee or of a helper converts it to. `ir.Func.reuse_wide` makes the low bits of a sum a
  cast of the whole sum where the function computes that anyway. It runs last, because building such a node again
  narrows it again, unless `recall` has found it. `src/emit/statements/tree` builds the test of a loop again after the plan is made, so it
  checks that the new one needs nothing else (`Builder.made_of`). `unit` keeps every cast. `tests/fixtures/casts.c` has the shapes.
- Only a format of the C library says that `%d` reads an `int` (`src/emit/types/arguments` cuts those arguments). A function of the
  program may read a word there, and C leaves the upper half of the register open for an `int`, so its arguments stay
  as wide as the code made them (`wide_rest` in `tests/fixtures/casts.c`).
- Code that nobody optimized still has the statements of its source. `src/lift/plain` recognizes a function like that: it
  uses no parameter straight from the register, and what changes in its loops is on the stack, or, without loops, it
  loads what it has just stored. For readable output, `World.lift_as_written` then lifts it once more with its variables
  in memory (`Slot.in_memory`), and `src/emit/variables/locals` stands for each of them with a phi of all that is stored there. All
  analysis uses the first form, so a wrong guess changes the style and not the meaning. The one exception: a test that
  leads straight to the return shows that there is no result (`Lifter.skips_result`), unless a caller uses one.
- In such code, GCC has a `nop` for each `break`, `continue`, `goto` and `return` that only depends on a test, and Clang
  a block with nothing but a jump right after the test (`Func.jumps`, `Tree.Pin`). A way out of a loop without one is
  part of the loop's condition. What is in a register where two paths meet is one `?:`, because a variable that both
  set is stored twice. Some things look the same all the same: `return a ? b : c` and two returns, `if (a && b)` and two
  `if`s, `a` and `a != 0`. A result that is used right from its register was used inside of the expression, so the call
  goes there as well (`call_can_move` in `src/emit/variables/plan`). But C may read the rest of the expression before or after the
  call, so nothing else in there can be memory that the call can change. That goes for the calls in its arguments as well, which
  move along with it (`passes_loads`).
- In `decompile` and `fragments`, a call that supplies one argument on just one path can stay in that arm of `?:`.
  A second use, a change of argument width or another argument that can read memory keeps the assignments separate.
- With few cases, or numbers far apart, a compiler turns a `switch` into tests: `==`, `<` to halve what is left, and
  bits of a mask for cases with the same code. `src/ir/switches` does not know these forms. It follows numbers through all
  tests of one value and sees where they come out, each number next to a constant and one between any two of them. What
  does not only depend on where the number lies, as a bit of a mask, has to be asked for every number.
- Tests in a row can also be `if`s. In unoptimized code, all tests of a `switch` come before all of its cases. In
  optimized code, GCC starts with the number in the middle, then halves what is left with `<` for the same number, and
  both compilers look into masks. What shows none of this stays as `if`s. Clang makes a `switch` of `if`s itself, so
  with up to three numbers its code is the same for both.
- `return f()` and `f()` at the end are the same code, and so are `return *p = x` and `*p = x`. On ARM, so are
  `return a` and `return` for the first argument. Such a function only returns nothing if there are callers and none
  of them looks. Dropping a result is worse than showing one too many. Numbers are more
  careful (`World.shows_unwanted`): one goes once all callers were analyzed with it, and none of them looks at it or hands
  it on. Words do not have that yet, so `static int f()` behind `int g() { return f(); }` can still end up without a result.
  The code can also contradict itself: no function returns a `float` on one path and a `double` on another. Only widths
  that it shows itself count for that (`Candidate.is_mixed`). The result of an unknown function is as wide as the others.
- A check of the stack protector settles it for some of these. Compilers take `rax` or `x0` for it once nothing needs that
  any more, so if they take others right before a return, the register has the result (`Lifter.spared_results`). In
  21 programs and libraries of Ubuntu for x86-64 and ARM64, no function without a result did that on a way to `ret`, compared with
  their debug information. Before a jump to another function some do, as the address can be in the register. What a
  call left there is then also the result of that call (`World.note_spared`). The check does not show how wide a result is or
  whether there is a second word, and on ARM64 only GCC's form (`subs`, then a cleared register) says something, since
  Clang compares in `x8` and `x9`. i386 was not measured and is left alone. It says nothing about others that call the same
  function: `void drop() { pass(); x = 9; }` and `int drop() { int n = pass(); x = 9; return n; }` are the same code. If only
  such a check shows the result of `pass` and nothing in the file can call `drop`, that one returns nothing
  (`World.ignores_guarded_result`). Any reference to it from code or data that the analysis does not see keeps the result.
- Whoever uses a word also uses what others returned for it, so that goes down the chain (`World.pass_use`), up to a
  function that has made a number itself. It does not settle that a function has a word: on ARM, what a call leaves in
  `r0` is also where the next one finds its first argument (`World.shown_words`).
- That one says nothing by itself (`World.lies_there`), unless the callee does more with it than to leave it there for yet
  another call (`Finished.reads_first`), or nobody knows the callee and the code has put a word into another register for
  it. The other way round, a number that another call left, or that went to memory, is no argument if the code has put words
  in place for the call (`CallFacts.was_there`). Without both, a `float` or an `int` far away changes with every call that
  hands its registers on.
- A function of another file returns a word if a caller looks at one and none calculates with a number, and the other way
  round (`World.is_word_import`, `World.is_number_import`). On x86-64, a structure can have both.
- On 32-bit ARM, an instruction with a condition leaves something on one way only if its block ends with a branch on the same
  condition (`Lifter.chosen` for the value, `Trail.only_to` for whether it is there for a return).
- A number that is only handed on is as wide as what callers want of the function that does so. The register alone says
  64 bits, and one such claim makes a `double` of every `float` further down (`World.note_results`). Whoever calculates with
  the lower half alone wants a `float`, also if the upper one stays where the next call may look.
- `xor eax,eax` before the return can be `return 0`, but compilers also clear the registers that were in use if they are
  asked to (`-fzero-call-used-regs=used`). Next to a number that a call left, nothing in the function tells the two apart.
  In `unit`, a proven non-returning tail call ends that path without contributing result registers. Reading does
  the same for a word that a call supplies across a branch if it comes from a calculation or reaches a shared
  return (`World.keeps_call_word`). A lone comparison of a loaded word can just be a check. Otherwise a jump
  beside a dedicated result can still show the C return type of the callee: `return luaL_error(...)` next to
  `return 0` (`World.dead_returns`).
- On 32-bit ARM a call can supply a new low word while the high word is the incoming `r1`. With no caller to
  distinguish this from a scalar result, `unit` preserves both. An explicit, separate restore of `r1` for the
  return also shows the reader the upper half; leaving it untouched or popping it with the saved link
  does not. The latter can just undo the push that aligned the stack for the call.
- On ARM64 a function can use its first argument only to return it. Where its caller discards that
  result, leaving `x0` unchanged after a void call is not evidence that the earlier call returns a word.
  For reading, keep the argument position but not that spurious use. A fresh write, a real earlier
  result, a read in the callee or a caller that uses the return still counts.
  At a join, one arm may set an argument that the callee ignores while another only has a call
  clobber. Keep the explicit word and any independent uses of the original join. If an incomplete
  receiver is already waiting to be analyzed again, recheck its tentative first argument once
  before treating the previous call as a source of that word.
  A callback can leave the direct receiver's first slot unused too, if the receiver replaces
  `x0` before every call and never reads it, even to make a copy.
- On Darwin ARM64, `x8` can hold the address of a callback slot for authentication. If the
  target load itself sets that address and the branch uses it, the call need not write a
  structure there. A separate setup of the same address is different. The object can be a join
  of ordinary arguments and loaded pointers, once every block on the way has all its predecessors
  (`Lifter.is_object`). A local buffer or the incoming `x8` on one edge keeps the structure. A stack probe can also
  leave an allocation size in `x8`. For reading, require a unique mapping from initializer
  offsets to function starts, a read-only slot and the complete page walk before using its
  special `x9` argument. This does not resolve other pointers or apply to `unit`.
- An ARM64 dispatcher can return a status of its own on one path and hand on the 32-bit status of a
  wrapper on another without testing it. For reading, a copy shows that the wrapper returns it: a join
  in a preserved register, or another call with a new `x0` in the same block before the word goes
  back (`saves_status`). A bare handoff, another saved value or a 64-bit source shows nothing.
- An ARM64 receiver with a call that nobody knows can still ignore a middle argument word, if every
  first call on the way from its entry gets a new value there and nothing reads the old one, not even
  for a copy (`replaced_middle_words`). For reading, a caller's word that only an earlier direct call
  left there is then 0 (`unprepared_clobber`): on each way it comes from a call that is analyzed as a
  whole and does not keep the register. A word that reaches such a call unchanged stays, also if
  the receiver writes over it later.
- An ARM64 exception handler can keep a preserved register in `ELR` instead of on the stack. `msr` and
  `mrs` of the same `ELR` in one block, with only integer work between them, give back all 64 bits, so
  the register is not changed (`reads_written_elr`). Both system accesses stay in the output.
- Assembly can list the start of another function inside a leaf that goes on in the first one's frame
  and jumps back to its ending. `cfg.shared_frame_arm64` keeps both in one graph if the continuation
  has no prologue or return of its own, the depth of the stack agrees and both ranges are a closed
  leaf. A return of its own, another depth or a boundary that something else names makes it a tail call.
- A place on the stack whose offset is a byte from a read-only table ends at the largest of all 256
  entries plus the widest access (`table_reach`). Only finding variables uses that bound, not the
  arguments of calls. Vector registers that a leaf saves above it are then only saved. An index
  that nothing bounds can read them, and they stay parameters.
- Most queries only analyze a few functions, so that no known caller looks at a result proves nothing by itself.
  `src/lift/inference/mentions` finds every call, jump and address of a function without analyzing the code around it, and
  `World.sees_callers` says whether all of them were analyzed. An address in code or data and an export count as a
  caller that nobody knows. The zero displacement of a long x86-64 alignment nop does not.
- On x86-64, a caller that only prepares registers and jumps on does not show that a result is unwanted unless its own
  callers are all known, through any number of such jumps (`World.is_relayed_away`). This includes a callback selected
  by a conditional move, as in `fold_either`. A separate call, memory access or another way out can still hide a result.
- A named x86-64 function can end with another one whose other callers all ignore the result. If it also has a way out
  that only leaves a word it has tested, up to four small callers of the other function are looked at, and the result
  goes if none of them uses it or hands it on to somebody unknown (`World.ask_about_forwarded`).
- A query by name analyzes the function with all that it leads to, as `unit` does, its callers (`World.find_callers`),
  and what else those call, but not what that leads to in turn: from a few callers, this is most of a large program. So
  the types that a caller has from further away are missing in the answer, and `decompile FILE` can show more. It can
  also show less, where it finds uses of a record that do not fit together.
- Callers and what else they call are witnesses (`Scheduler.witnesses`): nothing prints them, and what the signature of a
  witness leaves out is no evidence. If it calls something that nobody analyzed, it may take more than it shows, keep
  more registers or never return (`World.is_partial`). So a call of it can have further arguments. Wherever the answer
  would depend on what is not known there, the witness is analyzed with all that it leads to after all, since neither
  "yes" nor "no" would be safe. It may take the result of the function in question, its second word or its upper half
  from the register where that has left it (`World.open_results`), or lose a register whose content would otherwise be a
  further parameter (`World.open_limits`). On i386, the former is so for any call, since a compiler can choose `eax` and
  `edx` for arguments, and nothing guesses that. A value that was moved into an argument register is there for the call,
  with all bits that were moved. A witness that a function in question turns out to call is analyzed like that, too.
- On 32-bit ARM and MIPS, a caller that uses both words can show a result that the function's own code does not.
  A query knows few callers of what the function in question calls. So where that leaves its second word in the register in which the next call finds an
  argument, or hands on both words, a few callers of the other function are looked at as well (`World.ask_about_seconds`),
  and the callers of one that only hands both on. Without that, `sqrt` with soft float returned 32 bits. These callers
  have no say in anything else, not even about other functions that they call (`World.has_a_say`), since they are only a
  few of many: with one that has an `int *`, `malloc` returned one. That none of them uses a result at all is no reason to
  drop it, either (`World.unsure`). That the next callee reads the register itself is no evidence. It was tried, and in
  one libc, functions with an invented second parameter convinced each other that `free` and `getenv` return 64 bits.
- What one caller passes says nothing about the others, and neither does what it does with a result. A parameter only
  becomes a structure of the C library if all analyzed callers agree, and a result only if the function itself shows
  it. What one caller finds out stays with its call (`HERE` in `src/emit/types/prototypes`). Calls to itself do not count.
- `decompile` declares no globals, so where `g_x` stands alone, that is its value, and its address is `&g_x`, also for an
  array. Sums start from `&g_x[0]` or `(uint8_t *)&g_x`, since `&g_x + 1` is behind the whole array. Only tables whose
  definition it prints keep their name. `fragments` and `unit` have declarations and need none of this.
- `src/emit/types/prototypes` keeps what a pointer leads to apart for each field, because a structure can have both a `FILE *`
  and a `wchar_t *`. Constants only count where nothing else shows a type (`weak`): compilers store and compare
  several small fields at once.
- Facts about pointers also go through memory, from a field to all that is stored there or read from it. That is only
  safe together with `src/emit/types/numbers`, because a field can hold a number at other times (Lua's `TValue`, SQLite's `Mem`).
  It follows what the code calculates with, against and along the way that a value takes. What is a number for the
  function itself is one for its callers, too. What some caller passes, or what is in memory at times, only means
  that memory says nothing there. What memory shows fills gaps, and never overrules what the code does itself.
- In unoptimized code, a parameter and its copies have a part of the uses each. So the first form decides what the
  parameter leads to (`Prototypes.is_mixed`), and a copy whose uses do not agree hands no type on.
- A parameter is a `bool` if `World.sees_callers` holds and all pass 0 or 1, or if the function only asks whether it
  is zero (`is_only_tested`): C turns what a caller passes into 0 or 1, and nothing else would make a difference.
  `x & 1` asks for one bit, so that stays a number. The harness has to call such functions as C does (`as_c_calls`).
- Objects on the stack only become variables of their own if nothing that gets their address reaches past the end.
  Whatever a callee, a loop or an unknown function may reach stays in one array. So do an array and an address past
  its end that the code counts down from, and objects whose distance from each other the code uses as a number.
- Values of one function lead to the same record if a variable that the function follows can be any of them, or if one is a
  link of the other: loaded from a field that leads to the same type again, or stored there. A variable for two
  parameters does not count, because compilers merge the ends of unrelated paths. What only that connects may never
  cost a record: it is left out where the fields do not fit together (`Shapes.connect`).
- Compatible loads of the same imported standard stream share one observed view, not one value. A call can change
  the stream. Only a versioned GNU stream on Linux gives the buffer pointers their library names; the view is
  still not a complete `FILE`. If different streams disagree, each slot keeps its own compatible
  view. A local name or a pair of matching offsets does not establish the type. Generated
  tags avoid source names in both named and whole listings, including `structs`. Opaque declarations
  and enum names share that namespace even when there is no record definition to print.
- A wrong record is worse than none. So a function that shows only one place of what it gets connects nothing, but takes
  the record of what it gets if that is one: it may free anything, or look at a mark that all kinds of things have. If
  it also gets what has no port, like the address of a variable, it can be for a counter, and takes none. A
  field adds nothing to the record of a parameter, and says nothing if it goes to parameters with different records:
  the types of a union often start with the same fields (`Shapes.connect_fields`).
- Code that has an array mostly looks at its elements from the first one on and without a gap. So in one function, places
  of one width further behind or with a gap make a record (`is_apart`). In Lua, SQLite and zlib, 20 of 8,205 such
  parameters lead to a number, a text or an array. But in eleven programs with more arithmetic, like cglm and libjpeg,
  260 of 1,620 lead to numbers. So numbers from the first place on stay an array. That gives back all 164 that were right
  before, and costs 271 of 3,358 structures in the first three and 48 of 1,350 in the others. Single bytes are only fields
  behind the first eight, and if none is next to another (`are_flags`). An array of texts
  like `argv` and a pointer that moves (`moving_values`) make no record either, nor do such places between functions:
  they never clash, so what gets different things would look like one. `fragments` leaves all of these records out,
  since each access has a cast there: the pointer is a `void *`, and code adds bytes to that.
- Where one function finds several widths or kinds at one place, there is a union, or the compiler has read a part of a field, or
  written several at once. The record then has a gap there, and the accesses keep their casts (`clear_layout`). Not so for numbers
  that can be an array, for constants, which can go into a buffer, for a pointer that moves, and for a single place beside such a
  gap, which can be the second half of a number. Between functions, such places still count as a clash: without that, `TString` and
  `Table` in Lua had one record, and what `sqlite3Malloc` returns got one.
- Records and other pointer types spread across calls in two steps: `src/emit/types/propagate` finds out which parameters and
  results are the same record, and `src/emit/types/prototypes` everything else. In a declaration, a structure of the C library
  goes before a record, and that before an element type.
- `roundtrip.py --readable` tests these guesses, one function at a time. Compare the failures with those of the last
  version. An ARM64 leaf can return its first argument without writing `x0` (`gives_back`). With no known caller,
  `fragments` keeps the whole word only when the leaf tests that scalar, stores through another address, leaves
  `x0` unchanged and uses another argument register (`x1` to `x7`) for a fresh temporary after the last use of `x0`.
  It cannot tell whether the caller wants just the low word. Clang often uses `x8` and up even for `void` functions.
  Without other evidence the output then says `void`, which can lose a result (`gives_back`, `gives_back_part`,
  `gives_back_after_fill`). On ARM32, use sources with fixed-width types.
- A function in that check calls and reads a second copy of the original library (`Twin` in `roundtrip.py`), so that
  a failure blames one function and both versions change variables of their own. What the library does not export
  and what only has an address (`g_8c78`) is reached through pointers that a generated file fills in when the copy
  is loaded. Helpers come from the first lines of a unit, except `thread_offset`, which that file has as well.
  `unknown_` inputs are zero, as `UNDEFINED` is in a unit.
- On 32-bit machines the caller extends small arguments, so C drops the conversion of a parameter declared as a `char`.
  `src/ir/tidy` therefore only makes one smaller than 32 bits if the code converts nothing, or saved it at that width.
- A number that a function does not touch before it calls through a pointer is an argument if a caller has put one in that
  register: `World.given_numbers`, as `given` for integers. What a function of the program seems to return is no evidence,
  since one wrong `double` result would then give a parameter to every function down the chain. Nor is a number that the
  function uses for anything else, since it only is left in the register then: `sqlite3_bind_double` saves its number over a call
  that does not take it, and from there, it went to `sqlite3_mutex_enter` and 1,300 other functions.
  Nor are those that a function saves for its variable arguments (`numbers_before_list`): they are for whoever goes through the list.
- Compilers leave out an offset of a `va_list` that nothing reads, and save only the registers that can be read. If those are only
  the ones for numbers, there are 48 bytes between the start of the area and the first of them on x86-64: the saves look like
  variables that nobody reads, and have to stay in memory (`saves_only_numbers`).
- A register that is saved whole at its place in the area has no name, even if the list starts after it: then the code already took
  that number (`Variadic.is_consumed`), and the list is not what `va_start` writes.
- On ARM64, a number that is handed on has 128 bits if the function saved all of the register and put it back for the call, or if a
  caller has both halves of one number there (`World.wide_numbers`). That both halves are what the function was given shows
  nothing: where paths meet, that is so for every register that nobody touched, and 1,700 functions of SQLite got a `_Float128`.
  Nor does what a call left there, unless its signature is certain and nothing else uses it (`World.is_wide`): `total += x` leaves
  the sum in `q0`, and Lua with `long double` got 300 such parameters.
- On Darwin ARM64 a list of variable arguments starts on the stack even with registers free. A wrapper
  can build a format in a local buffer before passing it on with the list. Only use the original text
  when the builder preserves the bytes and there is room for the terminator. An unrolled reader can
  also take a first group unconditionally, then take more groups according to a named argument.
  For reading, the count can explain why no group follows the first. It cannot erase an actual store.
  A reader can also advance a saved copy of the entry stack pointer, checking a tag to stop
  and taking extra words for some tags. In reading modes, that loop distinguishes the stack
  list from a fixed object. Keep the registers actually used and every word supplied on the
  stack. An escaped cursor or a fixed incoming load leaves the longer prefix possible.
  At the first call in a fresh frame, a linker-declared string with no conversions can agree with
  an untouched first stack word and a direct, unchanged format handoff. This says what the caller
  supplied, not that the bytes are immutable. A later call on a null-result edge can use the same
  empty row if the intervening direct calls leave it private and the message address is first
  formed on that edge alone. An indirect call, a write overlapping the row, a restored-stack tail
  or a second reference to the message leaves the question open. Neither rule applies in `unit`.
- Elsewhere, words on the stack while registers for integers are free belong to a `long double` or to a structure that is too large
  for registers. Such a structure has any number of words: an odd last one is passed along with a zero, and what
  `rep movs` copied there counts in pieces of any size (`Lifter.guess_arguments`).
- On ARM64, GCC keeps the words for calls at the start of an array of variable size, where the stack pointer is, and
  the array itself begins behind them. `stack_place` knows that start, `ir.Func.room_above` how far the room goes: the
  least distance at which the function uses an address for more than to load or store there.
- A frame that is too large for one instruction comes from a number in a register (`mov x13, #4816`, `sub sp, sp, x13`).
  `src/lift/arm64/frame` follows such numbers within a block, so that the stack pointer is known in loops as well.
- Thumb code tests a bit by shifting it to the top, and a shift by a constant is a multiplication here. `Func.restore_bit_tests`
  makes `(x & 32) != 0` of `x * 0x4000000 < 0`, but only right before the output. The shift leaves its result in a register, and
  that the comparison reads it says that the function does not return it: done in `src/ir/simplify`, two functions of libgomp returned
  something all at once. Low bits against zero count if at most half are left: `x * 2 == 0` tests a `float` in a word for zero.
- Compilers join the place of an object and the constant part of an index: `s.v[k - 3]` is at `s - 12 + k * 4`, `table[k - 1000]` at
  `table - 4000 + k * 4`. By itself, such an address says nothing. `src/lift/sums` collects the sums of an address and an index, and asks
  which values the index can have (`ir.Func.values_at`), or at least its lowest one (`least_at`): from the tests on the way there, or
  from how a loop counts. A loop that goes down and tests without a sign must not step over zero, and `!=` only ends one that gets there.
- For structures by value, `find_sides` decides that way whether an address beside the arguments on the stack belongs to those or to
  memory of the function. If nothing was ever written there, it is the arguments. If the index does not show it, it is the closer of
  the two, with a note. That the address is no multiple of the word size is no sign: the rule for that read `s.v[k + 1]` from the
  frame, and in 20,767 functions of real programs it had no use.
- `sums_up` asks the same while functions are lifted, so that the structure becomes parameters and callers pass all of it. It costs
  little, since only functions that add something to an address of their own memory get further than its first loop.
- In a unit, the data of a file moves, and only the distances within one part of it stay. So `src/emit/unit/far` lets such a sum count from the
  table that the index leads to. The lowest index is enough for that. A sum that can lie in the table at its own address stays with it.

## Known gaps

- On ARM64, a function that leaves its first argument in `x0` and has no check of the stack protector shows nothing at the
  return, and a caller that goes on with `x0` only shows that the register was kept. GCC knows which registers a local function
  leaves alone, so that is no proof of a result. `rm_escape` of mawk returns its argument like that and is shown as `void`.
- A number that a call left still counts as an argument of the next one if only some of the ways there put a word in place:
  `int e(int a) { if (gi) d(); int r = ei(a); gi = 2; return r; }` is a `double` for x86-64 with `-O2` if `d` returns one.
- A field before the one whose address is passed can still become a separate variable if the compiler forms the address
  in one step and nothing shows where the object starts. An integer field can look like a private spill when every
  call-preserved register is busy, or only some paths store or read it. A floating-point field can be missed if the slot
  also holds an integer. In these cases the output can lose effects without a note (`src/lift/members`, #513).
- Files without section headers: a static program has no dynamic table, so its stubs for functions that it picks when it
  starts have no names. If such a file has constants in the same segment as its code and no `.fini` of the linker before
  them, they count as code. `.gcc_except_table` and `.ARM.extab` count as constants of the program.
- No model for AVX-512, SHA-512, most of MMX, `lahf`, `rcl`/`rcr` by `cl`, `fptan`, `fsincos` and BCD, for `rdsspd`, and
  for what writes to a shadow stack or changes to another one (`wrssq`, `rstorssp`, `saveprevssp`, `setssbsy`,
  `clrssbsy`). `rdsspq`, `incsspq` and `incsspd` have one, and show as calls of a helper. Behind one of them, the
  flags stay as they were if it is for numbers (`x86.keeps_flags`): one that names a vector register, a register of
  MMX or one for a mask, one of the floating-point unit, `emms` and a prefetch. Those of them that answer in the flags
  are the exceptions: `vucomish`, `kortestw`, `ktestw`, Key Locker, and `fcomi` where the registers of the unit could
  not be traced, next to `comiss`, `ptest` and `pcmpistri`, which have a model. Behind any other instruction without
  a model the flags are gone, unless it came with APX. So they are behind a vector instruction that the decoder has no
  name for, which shows as `(vector)`: `vcomxsd` of AVX10.2 is one, and the list of exceptions has it for the day
  that it gets a name. A condition that needs a flag which the processor leaves undefined is unknown as well, as a
  `jle` behind `shr rax, 2`. One such flag has a value for reading: the overflow flag behind `sar` by more than one
  place counts as clear (`Lifter.overflow_behind_sar`). The loops of OpenBLAS count on that (`sar rax, 2; jle` in
  `csum_k`), and an AMD Zen 3 and QEMU's emulation leave it clear for every count. A unit still takes that condition
  as unknown, because only the manual binds it. Behind `shr` and `shl` by more places, those two left the flag as one
  place would leave it, but no code in the nine libraries looked at asks for it there, so it stays unknown. And where
  the two ways behind a condition differ only in what
  an instruction without a model reads, no `if` is printed, but the loads that the comparison reads stay as
  assignments that nothing uses (`ztrsm_iunncopy` of OpenBLAS).
- Vectors on x86: `_mm_add_sd` and the like look the same as calculating with one `double`, so the upper half that they keep is not
  returned. Neither is one that a load cleared, nor by `_mm_move_epi64` in a function with calls (a `double` saved over a call looks the same), nor one in a function that also stores what it returns. Calls of imports without a
  prototype pass and return the lower half. Also without a note, and also in `unit`, only half is returned if a loop reads the register
  again after the last write (sums and ciphers), by `pshuflw` or `movhlps` alone, by a call through a pointer, and by a function
  that is not exported and whose callers only hand its result on. `cmpps` between `xmm0` and `xmm1` gives a structure of two numbers. For
  reading, square roots and conversions of all parts give `double`, and so does one loaded number in both halves. Vectors of 32 bytes only have their first half, with a note. On i386, none is a
  parameter or a result, and only reading one leads to a note. On Windows, only the lower half comes back, mostly with a note.
- Structures by value with more than 16 bytes that callers copy with AVX (they print a note).
- x87: no model for arithmetic while the unit rounds another way than to the nearest number (the functions of
  the math library that narrow a result, like `faddl` and `dsqrtl`), and none for a control word that another block
  put in a place on the stack which the function also uses for something else (`jnl`, `ynl`). `fnclex` does nothing, so what `fnstsw`
  reads after it can be older. `__scalbl_finite` pops from an empty register stack on one path, which loses it. Nothing keeps
  calculations in order with a call that sets the direction of rounding, like `fesetround`, and there is no note.
- ARM64: no model for SVE, SME, `fcmla`, `fcadd`, products of matrices and dot products beyond v8.2 (`usdot`, `sudot`,
  `bfdot`, `bfmlalb`, `smmla`), `bfcvt`, `frint32x` and its relatives, `fjcvtzs`, ordered loads and stores of vector
  registers (`ldapur`, `stlur`, `ldap1`, `stl1`), memory tags, `cpy`/`set`, `crc32`, and flags as a number
  (`mrs nzcv`). Behind one of them, the flags stay as they were where the instruction cannot change them
  (`arm64.Insn.keeps_flags`): those on vectors and on single numbers, the loads and stores of vector registers, what
  SVE and SME have outside of vectors, and `crc32` with the others that take two registers. Behind any other they
  are gone, also where the processor keeps them: the loads and stores of memory tags, `ldraa`, the atomic pairs,
  `msr` and `sys`. Assembly
  that jumps from one function into the
  middle of another (AES and SHA-3 in OpenSSL) comes out in pieces, with notes.
- What an instruction without a model reads from a vector or floating-point register counts on x86, on ARM64, on
  MIPS and for instructions on vectors on 32-bit ARM. There, a function returns a vector as the numbers that C has
  for it, at most four `double` from `d0` to `d3`. So what a helper of assembly leaves for its caller in another
  register is still a note, and a function that ends with a vector in `d0` returns it, also where it was only left
  over, as all of the register even if its callers read a `float`. A wrapper that sets such a register for the
  function that it ends in gets a note that the number may be the result. The halves of a `q` register that one
  instruction writes are values of their own: if the function reads only one, the other looks made for the next call
  through a pointer, which then gets it with all registers before it. The address that a load without a model moves
  over the stack of the caller is not followed: a loop over it goes on with `UNDEFINED`. How many bytes a coprocessor
  takes or leaves is its own affair, so all memory from its address on counts as written. In a file that passes
  numbers in general registers, no vector
  register is a parameter and none leads to a note. On
  ARM64, most of SVE is not decoded at all, so a function ends at the first such instruction, and the registers for
  predicates and `za` have no
  variable. A register that such an instruction saves on the stack counts as read like any other, so `str z8, [sp]`
  leads to a note that the function reads `v8`. On x86, the registers that came
  with AVX-512, `zmm16` to `zmm31` and those for masks, have no variable, and neither have those of MMX. What such an
  instruction reads from the registers of x87 is not counted, and it is written there with no more than the first 16
  bytes known of a vector.
- A caller that takes a word from the register for results after a call whose callee returns a number gets the bits of
  that number, as `(int32_t)f64_to_bits(f())`, if it uses nothing else of the call (`Printer.own_result`). The word is
  only what the call left there.
- 32-bit ARM: the address that a load or store without a model has moved along is no result for reading, and
  nothing that the function leaves for its caller (`Lifter.arm32_unmodelled`, `Lifter.advanced`). So a function that
  returns it has none there: `x264_nal_escape_neon` returns the end of what it wrote, and comes out as `void` for
  reading. Nothing in such a function tells it from the many that return nothing, and only a call through a pointer
  uses what it returns. A caller in the file that goes on with the register makes it a result. In `unit`, the
  function returns the address, with what is in `r1` as a second word, and so do the many functions of assembly that
  end with such a store and return nothing. What a function computes for the next such access and leaves in `r0` is
  still a result for reading where every way out leaves it there and nobody in the file calls the function, as for
  any loop: a loop over rows that adds the rest of a row behind the last store of each, with one way out, comes out
  with a result that it does not have.
- What an instruction takes that is asked by a number is only counted for `rbx`, `rcx` and `rdx` of `encls`, `enclu`,
  `enclv`, `getsec` and `pconfig`. What an enclave and its host hand each other in other registers is not, nor what
  tboot leaves in `esi` and `edi` for the module that ENTERACCS starts, nor what `tdcall` and `seamcall` hand over
  beyond the number. Other requests that the manual of December 2023 does not have (EREPORT2, EUPDATESVN) count as
  not known. Of `vmcall`, `int` with another number than a system's, and `svc`, `hvc` and `smc` without a
  model, nothing is counted: what they take is up to whoever answers, unless that is a debugger. A function that only
  passes its parameters on to one of these has none. Nor is an argument on the stack counted where the size of what
  is read does not show, as for `xrstor`. After `encls`, `enclv` and `getsec`, the three registers count as changed
  whatever the number is, and after `enclu` every register does, although the compiler's own `sgxintrin.h` relies on
  most requests keeping them.
- 32-bit ARM: a request to a debugger has no model. Its text does not show the number of the request and what goes with
  it, which only count as read. A request that ends the program looks like any other, so the code seems to go on behind
  it and into the next function, with a note.
- 32-bit ARM: the loads of `ldm` with `^` and `pc`, which is how a handler that calls something returns from an
  exception, are not followed. It is text as the other returns from exceptions, but the stack pointer is lost with it,
  and the function gets a note about that.
- 32-bit ARM: no model for NEON, `crc32` and the instructions for AES and SHA.
- x86 has no model for these, either:
  - vectors: SM3, SM4, GFNI, AVX-VNNI in all variants, AVX-IFMA, AVX-NE-CONVERT and `maskmovdqu`.
  - whole numbers: `pushf`, `popf`, `cmpxchg8b`, `cmpccxadd`, `rep lods`, and `std` with all string instructions that go down
    after it.
  - x87: `fxam` of an empty register, `fincstp`, `fdecstp` and `fninit`.
  - what systems use: `in`, `out`, `cli`, `sti`, `int` with a number, `iretq`, `lgdt`, `rdmsr`, `wrmsr`, `xsave`,
    `fxsave`, control and debug registers. On i386 also `rdtsc` and system calls (`int 0x80`, `sysenter`).
- Stripped files without `.eh_frame`: some functions are not found, and how many depends on the program. In twelve
  programs of Debian 12, it was 7.5 % for ARM64, from 0.3 % in Bash to 22 % in `sed`, and 4.5 % for i386, up to 13 % in
  `gpgv`. On x86-64, it was 3 % in Tcl and 14 % in Python 3.13. Nothing refers to most of those, and they have no
  filler before them or come behind a jump through a register. For others, a jump leads there from code that `tails`
  does not get to, as in a `switch`. On ARM64, some are next to a jump through a register, where they look like labels.
  Go's table of functions (`.gopclntab`) is not read. Parts that GCC moved away are not found, either: a jump there
  looks like a call of `g_2400()`.
- Some labels in hand-written assembly may still count as functions. In `libdav1d`, 19 starts are left that nothing
  explains yet, apart from a few that are called through a register.
- Cortex-M calls can miss arguments on the stack, without a note, in two cases. With `-Oz`, Clang moves code that
  stores them into functions of its own (`OUTLINED_FUNCTION_1`). And where the code also uses the address of
  that place, as to check how deep the stack is, the first of them can look like a local variable.
- DWARF is only read from C units in the file itself. Compressed sections, split DWARF, type units, C++ and other
  languages, types in another unit (GCC's `-flto`) and functions in several pieces are left out, and so are functions
  with a pointer to a function, a union or an enum without a name in the prototype. One line on standard error counts
  what was left out, for each reason (`Info.notice`). It says nothing about fields, which are gaps in their record,
  prototypes of imports, copies that the compiler made of a function (`.constprop`), or debug files elsewhere.
- When GCC removes an argument on the stack in a copy of a function, the next argument can still get the name
  and type of the missing one, without a note. The check for shifted slots misses i386 and 32-bit ARM, a function
  that realigns its own stack, and `.isra` copies that receive what a pointer points to on the stack instead of
  the pointer, with the following words moved up.
- Clang can pass what a pointer points to without changing the prototype in the debug information. A chain of
  functions can show that they pass a number instead if one caller supplies it, the others leave it in the same
  register and the last one reads it. A query by name checks up to four more callers, each at most 8,192 bytes.
  When a pointer to a pair of `long` fields becomes two words, the loads of consecutive fields must agree with
  the words that the callee uses. Unrelated memory accesses and calls with declared integer parameters are
  fine, and so is a field as an index into an array of larger elements. If either word is a part of an address
  otherwise, or the callee calls an unknown function, keep the pointer.
  A `double` beside the record or a caller with the fields already in registers can still leave a wrong pointer
  without a note. A `double` replacing an unused `float` in the same register needs a
  caller that has set the whole number and a calculation with it in the callee; the pointer itself is no longer
  passed, so where it is says nothing. If the callers cannot all be seen or the two numbers have the same width,
  the output can still silently use the pointer.
- No separate dSYM, legacy PDB or OMAP address translation. Public symbols
  and DWARF entries without a type (`-g1`) supply names, not prototypes. Unresolved source types and bit-fields can
  leave gaps. Aggregate layouts not represented by the ABI model retain machine-level output.
- i386 uses cdecl, and arguments in `eax`, `edx` and `ecx` for functions whose code reads them without setting them
  (`src/lift/i386/registers.blood`). A parameter that the function never uses doesn't show, a number of 64 bits in two of
  them shows as two parameters, and which register came first in the source is a guess: `eax`, `edx`, `ecx`, or `ecx`,
  `edx` if there is nothing in `eax`. What a function finds in `eax` and only gives back on some way, as in
  `y < 0 ? x : 1`, is a parameter if a caller puts something there for nothing but the call, with an instruction that writes no other
  register, and nothing but calls in the file leads to the function (`World.given_back`). Without that, it shows as `in_eax`. Whether a push of such a register is an argument of a call that
  nobody knows the parameters of, or only moves the stack pointer, is up to the code around it (`Lifter.hands_on_register`): what else moves the
  stack pointer, whether the register is read again, what lies above, what the function and its callers do with the register, and
  how many places a text among the arguments has. If the same register is there twice and nothing settles it, the call gets a note. A register that is only pushed to move the stack pointer can still look like a
  parameter, most of all before a call with any number of arguments and no format. In SQLite with GCC at `-Os`, that
  happens to 12 of 1,970 functions. Their callers pass something for it that means nothing. Windows x64 uses positional registers, and MIPS32 uses O32. Other conventions,
  MIPS16, microMIPS and Release 6 are outside the current instruction and ABI models. If the header of a file names one of
  the first two, a message says so. Symbols tell which functions these are. Others without a size that
  lead to instructions which MIPS32 does not have get a note and do not go on in other functions (`Image.other_code`).
- Below an array of variable length, a step of the stack pointer by a fixed number of bytes is room for arguments if the code
  takes it back, or if it leaves the stack pointer unaligned in a function that aligns it for its calls, and does not come around again. All others are arrays
  (`argument_rooms`, `Lifter.grow_stack`). Two arrays of the same size at the same place cannot be told apart, which gets a note.
  Rounding can be right by chance, so the array is made as large as all of these steps together may need. A place that is computed
  from the stack pointer before the array, with an index or with what the function has kept on the stack, gets a note if it
  cannot be told apart from what was there before. So does a loop that lowers the stack pointer each time.
- Code hands values to functions of its own file in registers that the convention has no argument for: assembly (`al` in
  GMP, `rbx` in OpenSSL, `ip` and `r4` to `r6` in the stub for system calls in glibc's Thumb code) and GCC, whose nested
  functions find the variables around them through `r10`, `x18` or `ip`. `src/lift/calls/extra_registers.blood` finds them by the
  same rules as the arguments in registers on i386. They come behind all other parameters (`Signature.extra`,
  `Call.extra`) and keep names like `in_rax`: these conventions have registers of their own, and in front of those they
  would move every argument that C code outside of the file passes. A parameter needs an instruction that reads the
  register by itself. If it only meets other values where paths come together, that is a variable that one path leaves
  unset, which compiled code is full of, unless a caller has set the register right before the call (`World.handed`).
  Functions with a variable number of arguments, or with structures that debug information describes, and vector
  registers get a note instead (`Lifted.unset`), and so do calls in a fragment, which reach the original function.
- A function that only hands on what it found in such a register does not take it, or one function that stores all
  registers (`setjmp`, `getcontext`, a garbage collector) would give parameters to everyone who leads to it, up to
  `main`. It passes `UNDEFINED` (`World.settle_extra`). That goes for registers that a callee has to restore, and for
  system calls: a stub that does not know the number passes as many arguments as there can be (`abi.Extra.is_spare`),
  and one with a known number can have an argument that only matters for some of its uses (`reboot`).
- MIPS32: no model for integers of 64 bits in coprocessor 1 (`trunc.l`, `cvt.d.l`), its control register (`cfc1`,
  `ctc1`), `recip`, `rsqrt`, `luxc1`, `suxc1`, pairs of singles and MSA, and none for `rdhwr`, which says where the data of
  the thread is (`errno` inside a C library, or in a static program). A half of `lwl` and `lwr` whose other half is
  in another block, or behind a store that may be the same memory, has none either. `decompile` and `fragments`
  show `*(uint32_t *)` for such a word, which a compiler for MIPS would load with `lw`, and say so.
- On i386, a `long double` argument has three words and a number of 64 bits two, without any alignment. On Android and in
  the Microsoft C runtime, a `long double` is a `double`. On 64-bit Windows, MinGW's own `printf` family instead takes
  the address of an extended-precision copy for `%Lf`, and on i386 all of the number. Without symbols, only the code of
  the call shows which it is (`ir.Call.long_double`). A format that only shows once the whole function is lifted has
  the function lifted again, since it says how many words each argument has.
- On i386, functions that take their arguments off the stack (`ret N`) are known if they are in the same file, and so are
  `div`, `ldiv`, `lldiv` and `imaxdiv` (`src/lift/i386/removed.blood`). On Windows a caller can pass a local's address
  in the space it set aside for arguments and make that space again after the call. When the caller uses the local again
  and only this reading balances the stack at each return, the local is still at the address the callee was given.
  Elsewhere, after other imports and calls through a pointer, the code around the call tells whether four bytes are gone:
  the stack pointer is a multiple of 16 before the next call and back where it was at the end (`World.find_removed`).
  If nothing tells, it is taken to be where `cdecl` leaves it. A unit makes such a call safe for both, and `fragments`
  do if it passes an address on the stack first. In code that does not keep the stack at multiples of 16, only the end
  of the function tells. If that does not fit, there is a note. `stdcall` and `fastcall` functions with more than one
  word on the stack are plain C functions in the output, which leave it there.
- What a call leaves in a second register is lost, without a note, if only a call through a pointer takes it from there, as
  in `adder(w.a + w.b, w.c)` right after `w = make(x, y)` on ARM64, or if a function returns what one behind a pointer
  returned and nothing shows that it is two words. `tests/fixtures/i386.c` has such functions for i386 only.
- `ret 4` outside of Windows means that the function returns a structure (`World.takes_place`). A unit keeps the address
  as the first parameter of the C function, gives other files an entry in assembly that ends with `ret 4`
  (`TAKES_PLACE`), and calls what is not in the unit through `popping_call`. `fragments` show the structure as the result
  if every use of the address says which bytes it is for (`World.filled_place`). Otherwise the function has a note, and
  its callers use `popping_call`, too. The first 32 words are all that the entry of a function with variable arguments
  hands on behind those with a name.
- For x86-64 and ARM64, a `unit` can route a guarded call through an assembly stub to its landing pad
  when the image supplies a recognized handler table. This is not general C++ exception support:
  without a recognized table there is no such edge, and isolated fragments do not include those stubs.
- In a program that is linked statically, `error(1, ...)` of the C library counts as a call that returns, with a note:
  its code only ends the program for some arguments. A call of a weak function that the program does not have (`call 0`)
  counts as an
  instruction that cannot be decoded, so `__libc_start_main` and `__run_exit_handlers` may return there as far as the
  tool knows. On MIPS, code that runs into the next function ends there, with a note. Hand-written code whose last instruction is a call or a system call that does
  come back, so that it runs into the next function behind it, ends there. For a system call, and for a callee that may
  end the program, there is no note.
- Statically linked programs do not rebuild: calls of the functions that their startup code picks (`memcpy` and others
  with several versions) go through `.plt` entries that the unit does not define.
- Programs linked against musl do not rebuild, either: without symbols, their startup code counts as a function, so the
  unit defines `_start` a second time.
- Which of two "not a number" values an operation returns can differ, since C leaves it open.
- Large functions get notes about left-over registers that mean nothing.
- A pointer that goes down in a loop, from the end of an array on the stack, still gives wrong code without a note in some
  builds. Clang for ARM64 has the end of the array where the first argument on the stack would be. If each step is a number that shows
  in the code, that is an array (`goes_down`). With a step that is a variable, a unit is wrong for its code without optimization.
  `tests/fixtures/known_wrong/locals_down.c` has such a function. `tests/fixtures/*.c` leaves it out, and `--readable` gets the builds with `-O0`
  right.
- A caller still counts on the registers that a callee seems to leave alone in these cases: a table without
  a check whose next entry leads neither into the function nor to the start of another one; any table of whole addresses
  without a check, since a table of pointers to functions can follow it; a table entry
  that leads exactly to the end of the function, which is taken for a case that cannot happen; a function of the image
  that another library replaces when the program is loaded; and a `setjmp` in the image that returns twice.
- Large functions keep many `goto`s: where a store or call is shared by exits from nested loops or
  switches, removing the jump would need a copy of it or a flag. `src/emit/statements/tails` only copies up to four plain
  statements. Of the jumps in the optimized trusted programs, half lead to code with another label or a loop in
  it, one in eight to a few statements at the end of a branch or a loop body, and one in forty goes backwards or
  into a loop: there the compiler copied the test of a loop, and that copy would have to be found.
- A part of a result does not show if it is an argument that the function leaves where it was, or a value that it also uses
  itself, unless something in the file uses that part. Of the 200 functions in 10 builds that
  `roundtrip.py --interfaces 200 --seed 1` makes, that is wrong for 52 on x86-64, 48 on ARM64 and 18 on ARM32, all among
  those that only another library calls. What is left over in another register can also look like such a part. One known
  case has a caller in the file: `pass_145` (ARM64, seed 2, GCC -O1), whose caller uses all of a `double` that shows as two `float`s.
- On ARM64, `x8 = sp` can be a temporary for the ninth number or the address of a result: a read of another
  unwritten field in the same block counts for a result, but a copy to the stack does not, and a read after
  another call, in another block, of just the first field, or of a word also written later can still be missed.
- A function can also leave `x8` as it found it, and then nothing shows that a call gets it. If the function reads a word of its
  own result afterwards that it has not written, the call has (`Lifter.find_filled_place`).
- Mostly there is not even that: `struct s f(long a, long b) { return g(b, a); }` has the same code as one that returns a
  number. In a unit, the call gets `x8` anyway if nothing shows a number: neither what `f` does with it, nor what callers do
  with the result of `f` or of `g` (`World.open_places`). There is no note, since most of those return none. The text needs a
  variable of the thread for it, which a static program does not have when it starts, so there it is not done.
  Such a call by name jumps to the name (`HANDS_PLACE`), so what a signal handler leaves in that variable cannot send it elsewhere.
  A call through a pointer still can be, if the handler calls through one as well. A query by name does not see the callers, so it
  hands `x8` on in more functions than the whole file does.
- On i386, `decompile` and `fragments` show a result of 64 bits if something goes to `edx` right before a return, or if
  callers use what is there (`World.has_second`). The first does not count if a return certainly finds nothing there, or
  what a function leaves for which that is known. Callers are only wrong if no return finds anything, since a word of a
  structure can be left unset on some ways. What the code shows goes on to all that hand the result on
  (`World.shows_second`). What a caller says only counts for the function that it calls, since callers can be wrong: they
  push any register to align the stack. In one libc, one such guess about the function that sets `errno` turned about 100
  system calls into 64 bits. An address in the image is no upper half, but callers can still say that it is the second
  word of a structure. Where nothing shows, the upper half is lost, and there is no note: in a loop that goes on with the
  number, and for calls through a pointer, each without a caller in the file. A function that returns nothing or an `int`,
  but ends with a calculation of 64 bits or a call that returns as many, has the same code as if it returned all of it,
  and shows 64 bits. So does a cleared `edx` with `-fzero-call-used-regs`, if fewer than two returns in the file clear
  `ecx`, too.
- On ARM32 and MIPS32, `decompile` and `fragments` can show an `int32_t` for a result of 64 bits, without a note. A unit has
  both words.
  - One return hands on what a call left, and nothing shows that this has a second word: mostly with functions of other
    files. Then it does not count, either, that another return writes the
    second word right before it, as in `if (!a) return -1; return ext(a);`.
  - The function also uses the second word for something else, and the code does not show that the two registers have the
    halves of one number (`World.returns_halves` knows sums, differences, products, words next to each other in memory and
    bit operations on those). On 32-bit ARM, an unread write of `r1` also lets two constants, a shift across words or
    both words of a known call count, even if the callers here take only one word. A sign extension counts alongside
    another pair, including the unchanged argument. A loop that Clang multiplies in with `umlal` can still lose a word.
    On i386 and big-endian MIPS, that rule does not count, so `*p = a; return a;` with an
    `int64_t *p` loses the upper word.
  - On 32-bit ARM, a call that returns two words can leave the upper one behind. Where the callee's code alone
    shows the second word, a caller has to hand on both unchanged or put the upper word back itself. This can
    differ between paths: one can return a call's pair and another put back an argument or make a new pair.
    Reloading both words of a spilled call together is not such a write. An exclusive doubleword load (`ldrexd`) needs both registers
    even for a one-word result. An ordinary `ldrd` of a volatile value can look just like a two-word result
    even when the function returns only the lower word.
  - A caller in the file that uses the second word corrects this, unless all that the function returns comes from a function
    of another file: then the caller has `UNDEFINED` for that word.
- A jump shows as `goto *` if nothing says where it can go: to an address that the function works out (`jmp r10` after
  `lea r10,[r10+rax*8]`, in the assembly of libffi and GMP), to one out of the program's own data (a computed `goto`, in the
  matcher of `libonig`), or through a table that is not recognized as one. That goes for all machines. The note is "the jump
  at the end of block ... has unknown targets", the code behind it is missing, and a unit stops there with
  `UNMODELLED("goto *")`.
- Cortex-M0, in files without symbols: the search for functions does not follow a `switch` whose table has its address on
  the stack, or one of Clang's that ends with `add pc, rN`. Its cases can then count as functions of their own.
- What the decoders do not know ends a block with the note "cannot decode the instruction", and the code
  behind it is missing: on x86 what comes from other processors than those of Intel, AMD and VIA, and moves of the test
  registers of a 486; SVE and SME with vector registers on ARM64; and on Cortex-M what ARMv8.1-M added (`dls` and `le`
  for loops, which GCC writes for a Cortex-M55, and MVE).
- Code for APX comes out only as far as it uses REX2 with the old registers, `pushp`, `popp`, `push2`, `pop2` and `jmpabs`.
  Everything with a new register, a result of its own, `{nf}`, `ccmp`, `ctest` or `cfcmov` has no model. The same goes for 3DNow!,
  PadLock, Key Locker and far calls.
- `tools/compare_objdump.py` only finds what the files have. Generated instructions (words of real code with
  a few bits flipped for ARM, random prefixes and opcodes for x86) find more, and no tool for that is
  in here yet.
- Readable output still has two casts in a row for a signed variable that the code widens with zeros, as in
  `(uint64_t)(uint32_t)v * 16`: about 2,100 times in 690,000 lines of optimized programs. The variable would have to be
  unsigned. The same goes for what a function of the program takes behind a format.
- On MIPS32 and Windows x64, the area where a function keeps the arguments that came in registers shows as
  `__builtin_frame_address(0) + N`. A C compiler for MIPS has something else there, so such functions can crash when they
  are rebuilt, most of all those without optimization.
- A structure for a call that `rep movs` copies has a note if the number of words comes from memory, as with GCC at `-Os`
  and Clang at `-O0`.
- `decompile` and `fragments` often show a result where the source has `void`: something is left in the register, and
  no caller says that it is not wanted. In 213 such functions from 18 stripped x86-64 programs, this happened to 54.
- Too many parameters are left in three cases. A function that nothing calls directly passes on every argument register
  that it has not written when it calls through a pointer, because it could have that many. A function that shows a
  result in `xmm0` which the source does not have takes that register as a parameter, and so do its callers. And GCC for
  ARM64 can save only the registers that a `va_arg` may read, which `saved_rest` does not recognize.
- An index beside a structure by value in a function with an array of its own can belong to either. `l[k + 30]` with a negative `k`
  looks like `s.v[k + 1]`: the output takes the closer one and has a note. Before, half of these came out right by chance.
- For 32-bit ARM without optimization, `s.v[k - 3]` of a structure that starts in registers is read from the wrong place, without a
  note, if the function saves a register right below it (`word_before` in `tests/fixtures/by_value.c`).
- On 32-bit machines, `table[k - 1000]` without any test of `k` counts in a unit from what is 4,000 bytes in front of the table. If
  that is another variable, there is no note.
- A project refresh still reads and authenticates the eligible study packs, even those it never
  decompresses. Each refresh reconstructs the current world and checks ordered results and local inputs.
  It reads what every call passes, and of each study's report what the scheduler and `World.apply` take: the
  brief of the function, its notes and its direct calls. Applying those to the world is repeated in every run.
  A check still reads every owner of its list, and a list that several looks share once for each of them. It
  looks for the function of every address that the list names and copies what the image says about it, packs the
  name of every symbol and the start of a following function again, and hashes all the answers. The image hashes
  every page of the file at the start of every run. The proofs for groups of studies are packed and compressed in
  every run to see whether they have changed.
  A forward refresh still opens the three answer sections. On a miss it can need a whole component
  history, even for a local edit. Changed record or width
  contributions can require rejoining the observations. Numeric and extent propagation can still span
  a whole changed group. A broad fanout, a converging cycle, a width group that changed
  members or an oversized proof can cost a fresh solve. So can stack displacements too large to bound
  the effect of a field shift.
  Caller agreement, stack reach and text demands can cross the program.
  ARM32 aggregate inference reads the calls and register pairs of every final body.
  An edit can have a wide effect: a prototype for `lua_gettop` can change a field in a record shared
  by most of Lua, requiring hundreds of new descriptions.
