# bloodcomp

A disassembler and decompiler for ELF, PE and Mach-O files, written in Blood.
`decompile` prints C for reading; `unit` emits a translation unit for recompilation.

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

## License

[MIT](LICENSE)
