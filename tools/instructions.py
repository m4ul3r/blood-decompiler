#!/usr/bin/env python3
"""Writes a C file with one function for every vector instruction in src/arch/x86/tables.blood.

usage: instructions.py [--integer [--undefined]] [NAME...] > /tmp/instructions.c

Each function loads its registers from memory, runs the one instruction, and stores what it left behind,
flags included. There is one for the SSE form, for the 128-bit and for the 256-bit VEX form, with the
last operand in a register and in memory. With `--integer`, the instructions are those on general
registers, in every width. With `--undefined` as well, they also store the flags that the manual calls
undefined after an instruction: the output has to say that it does not know those, so none of the
functions may come out as WRONG. `roundtrip.py` then compares the decompiled functions with
what the processor does:

    tools/instructions.py > /tmp/instructions.c
    tools/roundtrip.py /tmp/bloodcomp /tmp/instructions.c --builds 'gcc -O1' --partial
"""
import os
import re
import sys

TABLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "arch", "x86", "tables.blood")
POINTERS = {1: "byte ptr", 2: "word ptr", 4: "dword ptr", 8: "qword ptr", 16: "xmmword ptr", 32: "ymmword ptr"}
# These need instructions or privileges that most processors do not have, or do something else entirely.
# A name that ends with `*` is one of FMA4, which only some old ones have.
SKIPPED = re.compile(r"gf2p8|^inv|^v?maskmovdqu$|\*$|\dkl$|^loadiwkey$|^encodekey")
IMMEDIATES = [
    (r"^(extr|insert)q$", [0, 1, 8, 16, 31]),
    (r"^vcmp[ps][sd]$", list(range(32))), (r"^cmp[ps][sd]$", list(range(8))),
    (r"round", [0, 1, 2, 3, 4, 8, 9, 10, 11, 12]),
    (r"pclmul", [0, 1, 0x10, 0x11]),
    (r"aeskeygen", [0, 1, 0x36]),
    (r"sha1rnds", [0, 1, 2, 3]),
    (r"ps[lr][lawd]|pslldq|psrldq|psr[al]", [0, 1, 3, 8, 9, 15, 16, 31, 33, 64, 200]),
    (r"palignr", [0, 1, 5, 8, 11, 16, 19, 31, 32]),
    (r"pcmp.str", [0x00, 0x02, 0x04, 0x08, 0x0c, 0x0d, 0x12, 0x14, 0x18, 0x1a, 0x30, 0x3a, 0x40, 0x44, 0x4c, 0x7b]),
    (r"extract[fi]128|insert[fi]128|blendpd|shufpd|permilpd", [0, 1, 2, 3, 5, 10, 15]),
    (r"perm2[fi]128", [0x00, 0x01, 0x13, 0x20, 0x31, 0x02, 0x08, 0x80, 0x21]),
    (r"cvtps2ph", [0, 1, 2, 3, 4]),
    (r"mpsadbw", [0, 1, 4, 7, 0x2a, 0x3f]),
    (r"", [0x00, 0x1b, 0x4e, 0x93, 0xd8, 0xff]),
]
# Which kind of numbers makes sense in the sources. `dpps` adds up numbers that may be "not a number" in
# different ways, and C does not say which one of two of those is the result.
KINDS = [
    (r"dpps", "f32"), (r"dppd", "f64"),
    (r"cvtdq2|cvtsi2", "i32"), (r"cvtph2ps", "u16"), (r"(ps|ss)(2\w+)?$|ps2ph", "e32"), (r"(pd|sd)(2\w+)?$", "e64"),
    (r"^v?pcmp.str", "u8"), (r"b$|bw$|bd$|bq$|ub|sb", "u8"), (r"w$|wd$|wq$", "i16"), (r"d$|dq$", "i32"), (r"q$", "i64"),
]


def rows():
    """The variants in the maps after the one-byte one, with the shorthands written out."""
    with open(TABLES) as table:
        text = table.read()
    for name in ["MAP_0F", "MAP_0F38", "MAP_0F3A", "GROUPS"]:
        body = re.search(rf'{name}: str = r#"\n(.*?)"#', text, re.S)[1]
        for line in body.splitlines():
            head, _, rest = line.partition(" ")
            if name == "GROUPS":
                if head in ("@12", "@13", "@14"):
                    for entry in rest.split(";"):
                        if entry.strip() != "-":
                            yield f"{entry.strip()} Hx Ux Ib"
                elif head == "@78":
                    yield f"{rest.split(';')[0]} Uo Ib Ib"
                continue
            if head.startswith("cc") or "+" in head:
                continue
            short = {"%": "^{} Vx Hx Wx", "&": "^{} Vx Hx Wo", "~": "^{} Vx Hx Wx"}.get(rest[0])
            for variant in [short.format(rest[1:])] if short else rest.split("|"):
                for half in variant.split("/"):
                    if "@" not in half:
                        yield half.strip()


def width(letter, wide, is_long, is_register):
    """The bytes that a size letter stands for, as in `Decoder.width`."""
    letter = letter or "x"
    if letter in "ykr":
        return 8 if is_long else 4
    if letter in "ai":
        return 4 if is_register else {"a": 1, "i": 2}[letter]
    if letter == "v":
        return 8 if is_long else 4
    small = {"b": 1, "w": 2, "d": 4, "q": 8, "o": 16, "m": 32, "x": 16, "j": 8, "h": 8, "f": 4, "e": 2, "z": 4}
    return {"x": 32, "j": 32, "h": 16, "f": 8, "e": 4}.get(letter, small[letter]) if wide else small[letter]


def choose(table, name):
    return next(value for pattern, value in table if re.search(pattern, name))


def function(name, operands, form, wide, is_long, in_memory, immediate):
    """The C text of one test, or None if there is no such instruction."""
    code, shown = [], []
    # Conversions such as cvtsi2sd have the same mnemonic and vector form for both integer widths.
    bits = "_64" if is_long and any(o[1:] == "y" for o in operands) else ""
    label = f"{name}_{form}{bits}{'_mem' if in_memory else ''}{'' if immediate is None else f'_{immediate:x}'}"
    # The blends without VEX, and one of SHA, read `xmm0` without naming it.
    first = 4 if "X0" in operands else 0
    bank = "ymm" if form == "256" else "xmm"
    saved, result = "vmovdqu" if form != "sse" else "movdqu", ""
    full = "ymm" if form != "sse" else "xmm"
    sources = {1: "rsi", 2: "rdx", 3: "rcx"}
    used_memory = False
    stores = False
    for place, operand in enumerate(operands):
        kind, letter = operand[0], operand[1:]
        if operand == "X0":
            code.append(f"movdqu xmm0, [rcx + 32]")
            shown.append("xmm0")
        elif kind == "I":
            shown.append(str(immediate))
        elif kind in "VHUL" or kind == "?" or (kind == "W" and not in_memory):
            number = place + first
            is_wide = wide and (letter in "mxj" or (letter == "u" and is_long))
            shown.append(f"{'ymm' if is_wide else 'xmm'}{number}")
            if place == 0:
                code.append(f"{saved} {full}{number}, [rcx]")
                result = f"{saved} [rdi], {full}{number}"
            else:
                code.append(f"{saved} {full}{number}, [{sources[place]}{' + 32' if place == 3 else ''}]")
        elif kind in "AK":
            # Places that are all in the first few numbers behind the address.
            size = width(letter, wide, is_long, False)
            index = "ymm6" if wide and not (kind == "A" and is_long) else "xmm6"
            few = "d ymm7, ymm7, 29" if kind == "A" else "q ymm7, ymm7, 61"
            code.append(f"vmovdqu ymm6, [{sources[place]}]\n\tvpcmpeqd ymm7, ymm7, ymm7\n\tvpsrl{few}\n\tvpand ymm6, ymm6, ymm7")
            shown.append(f"{POINTERS[size]} [rdx + {index}*{size}]")
        elif kind in "WME" and (in_memory or kind == "M"):
            size = width(letter, wide, is_long, False)
            used_memory = True
            base = "rdi" if place == 0 else sources[place]
            code.append(f"add {base}, 31\n\tand {base}, -32")
            shown.append(f"{POINTERS[size]} [{base}]")
            stores |= place == 0
        elif kind in "GEBR":
            size = width(letter, wide, is_long, True)
            number = 8 + place
            shown.append(f"r{number}" if size == 8 else f"r{number}d")
            if place == 0:
                code.append(f"mov r{number}, [rcx]")
                result = f"mov [rdi], r{number}"
            else:
                code.append(f"mov r{number}, [{sources[place]}]")
        else:
            return None
    if in_memory and not used_memory:
        return None
    has_lengths = "pcmpestr" in name
    if has_lengths:
        code.append("mov eax, [rcx + 64]\n\tmovsx edx, byte ptr [rcx + 68]")
    has_flags = re.search(r"comis|test|pcmp.str", name)
    if has_flags:
        code.append("cmp rdi, 0")
    shown = [s for s, o in zip(shown, operands) if o != "X0" or form == "sse"]
    if name in ("extrq", "insertq"):
        # The rest of the result is undefined, and so is what comes from beyond the 64 bits.
        if immediate is None:
            code.append("mov eax, 0x1f1f1f1f\n\tmovd xmm7, eax\n\tpshufd xmm7, xmm7, 0\n\tpand xmm1, xmm7")
        result = "movq [rdi], xmm0"
    # The tables write a choice of encoding as a part of the name.
    code.append(f"{name.replace('{vex}_', '{vex} ')} {', '.join(shown)}")
    if has_flags:
        code += [f"set{flag} [rdi + {32 + k}]" for k, flag in enumerate(["z", "c", "s", "o", "p"])]
        if "str" not in name:
            result = ""
        else:
            result = "mov [rdi], ecx" if name.endswith("i") else f"{saved} [rdi], {'ymm' if form != 'sse' else 'xmm'}0"
    if has_lengths and name.endswith("m"):
        pass
    if not result and not stores and not has_flags:
        return None
    code.append(result)
    kind = choose(KINDS + [("", "u8")], name)
    if has_flags and "str" in name:
        # The mask or the index is somewhere else than the first operand.
        code = [c for c in code if c]
    body = "\n\t".join(c for c in code if c)
    text = "\\n\\t".join(body.replace("\t", "").split("\n"))
    symbol = re.sub(r"\W", "_", label)
    return (f"//@ void {symbol} u8* {kind}* {kind}* {kind}*\n"
            f'__asm__(".intel_syntax noprefix\\n.globl {symbol}\\n.type {symbol}, @function\\n{symbol}:\\n\\t{text}\\n\\tret\\n.size {symbol}, . - {symbol}\\n.att_syntax prefix\\n");\n')


def variants(entry):
    """Every form of a table entry: the name, its operands, which form, and the flags that choose it."""
    words = entry.split()
    if not words or words[0] in ("-", "=") or not any(o[0] in "VWUH" and o != "X0" for o in words[1:]):
        return
    if any(o[0] in "PQN" for o in words[1:]):
        return
    marker = words[0][0] if words[0][0] in "^!" else ""
    names = words[0].lstrip("^!").split(":")
    operands = words[1:]
    longs = [False, True] if len(names) == 2 or any(o[1:] in "yk" for o in operands if o[0] in "GEBWRAK") else [False]
    has_wide = any(o[0] in "VWHU" and o[1:] in ("x", "m", "j", "h", "f", "e", "u") for o in operands)
    for is_long in longs:
        name = names[-1] if is_long else names[0]
        if marker != "!":
            legacy = [o for o in operands if o[0] not in "H?"] if "I" not in "".join(o[0] for o in operands) or operands[0] != "Hx" else operands[1:]
            yield name, legacy, "sse", False, is_long
        if marker:
            vex = ("v" if marker == "^" else "") + name
            only_wide = any(o in ("Vm", "Wm") for o in operands)
            if not only_wide:
                yield vex, operands, "128", False, is_long
            if has_wide:
                yield vex, operands, "256", True, is_long


REGISTERS = {
    1: ["r8b", "r9b", "r10b", "cl"], 2: ["r8w", "r9w", "r10w", "cx"], 4: ["r8d", "r9d", "r10d", "ecx"], 8: ["r8", "r9", "r10", "rcx"],
}
# The flags that an instruction leaves undefined. A shift by one place defines the overflow flag as well.
UNDEFINED = [
    (r"^(lock_)?(and|or|xor|test|add|sub|adc|sbb|cmp|inc|dec|neg|xadd|cmpxchg|popcnt)$", ""), (r"^(rol|ror|rcl|rcr)_1$", ""), (r"^(rol|ror|rcl|rcr)", "o"),
    (r"^(shl|shr)_(any|width)$", "co"), (r"^(shl|shr|sar|shld|shrd)_1$", ""), (r"^(shl|shr|sar|shld|shrd)", "o"), (r"^i?mul$", "zsp"), (r"^i?div(_two_words)?$", "zcsop"),
    (r"^bs[fr](_any)?$", "csop"), (r"^(lock_)?bt", "sop"), (r"^[lt]zcnt$", "sop"), (r"^(andn|blsr|blsi|blsmsk|bzhi)(_memory)?$", "p"), (r"^bextr(_memory)?$", "sp"), (r"", ""),
]
# See `--undefined`.
STORES_UNDEFINED = "--undefined" in sys.argv


def integer(label, size, setup, text, results, after=()):
    """One test on general registers: `r8`, `r9`, `r10` and `rcx` have numbers, and `rsi` leads to some."""
    symbol = re.sub(r"\W", "_", f"{label}_{size * 8}")
    undefined = "" if STORES_UNDEFINED else next(value for pattern, value in UNDEFINED if re.search(pattern, label))
    code = ["mov r8, [rdx]", "mov r9, [rdx + 8]", "mov r10, [rdx + 16]", "mov rax, [rdx + 24]", "mov r11, rcx", "mov rcx, [rdx + 32]", "mov rdx, [rdx + 40]", *setup]
    # Flags that the instruction does not touch have to stay what this makes them.
    code += ["cmp r11, 1", text]
    code += [f"set{f} [rdi + {40 + k}]" for k, f in enumerate("zcsop") if f not in undefined]
    code += after
    code += [f"mov [rdi + {8 * k}], {r}" for k, r in enumerate(results)]
    body = "\\n\\t".join(code)
    return (f"//@ void {symbol} u8* i{size * 8}* i64* u64\n"
            f'__asm__(".intel_syntax noprefix\\n.globl {symbol}\\n.type {symbol}, @function\\n{symbol}:\\n\\t{body}\\n\\tret\\n.size {symbol}, . - {symbol}\\n.att_syntax prefix\\n");\n')


def integers():
    for size, (a, b, c, count) in REGISTERS.items():
        memory = f"{POINTERS[size]} [rsi]"
        after = "mov rsi, [rsi]"
        for name in ["add", "or", "adc", "sbb", "and", "sub", "xor", "cmp", "test", "xadd", "cmpxchg", "xchg", "mov"]:
            yield name, integer(name, size, [], f"{name} {a}, {b}", ["r8", "r9", "rax"])
            yield name, integer(f"{name}", size, [], f"{name} {memory}, {b}", ["r9", "rax"]).replace(f"{name}_{size * 8}", f"{name}_to_memory_{size * 8}")
            if name not in ("test", "xadd", "cmpxchg", "xchg"):
                yield name, integer(name, size, [], f"{name} {a}, {memory}", ["r8"]).replace(f"{name}_{size * 8}", f"{name}_memory_{size * 8}")
            if name not in ("xadd", "cmpxchg", "xchg"):
                yield name, integer(name, size, [], f"{name} {a}, -5", ["r8"]).replace(f"{name}_{size * 8}", f"{name}_number_{size * 8}")
        for name in ["add", "or", "and", "sub", "xor", "xadd", "cmpxchg"]:
            yield "lock", integer(f"lock_{name}", size, [], f"lock {name} {memory}, {b}", ["r9", "rax"])
        for name in ["inc", "dec", "not"]:
            yield "lock", integer(f"lock_{name}", size, [], f"lock {name} {memory}", [])
        if size > 1:
            for name in ["bts", "btr", "btc"]:
                yield "lock", integer(f"lock_{name}", size, [f"and {b}, 63"], f"lock {name} {memory}, {b}", [])
        for name in ["inc", "dec", "neg", "not"]:
            yield name, integer(name, size, [], f"{name} {a}", ["r8"])
        for name in ["mul", "imul"]:
            yield name, integer(name, size, [], f"{name} {b}", ["rax", "rdx"])
        # Divisions that cannot overflow. In the second kind, the dividend has two words: the remainder of another
        # division is less than the divisor, and what `imul` leaves is a product of it.
        wide = {1: "movzx ax, al", 2: "xor edx, edx", 4: "xor edx, edx", 8: "xor edx, edx"}[size]
        long = {1: "cbw", 2: "cwd", 4: "cdq", 8: "cqo"}[size]
        yield "div", integer("div", size, [wide, f"or {b}, 1"], f"div {b}", ["rax", "rdx"])
        yield "idiv", integer("idiv", size, [f"and {b}, 0x7f", f"or {b}, 1", long], f"idiv {b}", ["rax", "rdx"])
        upper, result = ("ah", "al") if size == 1 else ({2: "dx", 4: "edx", 8: "rdx"}[size], {2: "ax", 4: "eax", 8: "rax"}[size])
        yield "div", integer("div_two_words", size, [f"or {b}, 1", f"mov {result}, {c}", f"mov {upper}, 0", f"div {b}", f"mov {result}, {a}"], f"div {b}", ["rax", "rdx"])
        yield "idiv", integer("idiv_two_words", size, [f"or {b}, 1", f"mov {result}, {c}", f"imul {b}"], f"idiv {b}", ["rax", "rdx"])
        for name in ["rol", "ror", "rcl", "rcr", "shl", "shr", "sar"]:
            for n in sorted({0, 1, 3, 7, size * 8 - 1}):
                yield name, integer(f"{name}_{n}", size, [], f"{name} {a}, {n}", ["r8"])
            # Some flags are undefined after a shift by more places than there are.
            yield name, integer(f"{name}_cl", size, [f"and ecx, {size * 8 - 1}"], f"{name} {a}, cl", ["r8"])
            # The processor takes five bits of the number, or six, whatever the width is.
            yield name, integer(f"{name}_any", size, [], f"{name} {a}, cl", ["r8"])
            yield name, integer(f"{name}_width", size, [], f"{name} {a}, {size * 8}", ["r8"])
        for condition in ["o", "no", "b", "ae", "e", "ne", "be", "a", "s", "ns", "p", "np", "l", "ge", "le", "g"]:
            if size > 1:
                yield "cmov", integer(f"cmov{condition}", size, ["mov r11, r10"], f"cmov{condition} {a}, {b}", ["r8"])
            else:
                yield "set", integer(f"set{condition}", size, ["mov r11, r10"], f"set{condition} {a}", ["r8"])
        if size == 1:
            continue
        for name in ["shld", "shrd"]:
            for n in sorted({1, 5, size * 8 - 1}):
                yield name, integer(f"{name}_{n}", size, [], f"{name} {a}, {b}, {n}", ["r8"])
            yield name, integer(f"{name}_cl", size, [f"and ecx, {size * 8 - 1}"], f"{name} {a}, {b}, cl", ["r8"])
        yield "imul", integer("imul", size, [], f"imul {a}, {b}", ["r8"]).replace(f"imul_{size * 8}", f"imul_two_{size * 8}")
        yield "imul", integer("imul", size, [], f"imul {a}, {memory}, 77", ["r8"]).replace(f"imul_{size * 8}", f"imul_three_{size * 8}")
        for name in ["bt", "bts", "btr", "btc"]:
            yield name, integer(name, size, [], f"{name} {a}, {b}", ["r8"])
            yield name, integer(f"{name}_number", size, [], f"{name} {a}, 9", ["r8"])
            yield name, integer(f"{name}_memory", size, [f"and {b}, 63"], f"{name} {memory}, {b}", [])
            # The bit can lie in another word, also in one before the address.
            yield name, integer(f"{name}_far", size, ["add rsi, 64", f"and {b}, 1023", f"sub {b}, 512"], f"{name} {memory}, {b}", [])
        for name in ["bsf", "bsr"]:
            yield name, integer(name, size, [f"or {b}, 64"], f"{name} {a}, {b}", ["r8"])
            # Of zero, which half of the numbers are here. Processors then leave the register as it was, and compilers rely on it.
            yield name, integer(f"{name}_any", size, ["test r10b, 1", "mov r11d, 0", f"cmove {b}, {'r11' if size == 8 else 'r11d' if size == 4 else 'r11w'}", "mov r11, rcx"], f"{name} {a}, {b}", ["r8"])
        for name in ["tzcnt", "lzcnt", "popcnt"]:
            yield name, integer(name, size, [], f"{name} {a}, {b}", ["r8"])
        yield "movbe", integer("movbe", size, [], f"movbe {a}, {memory}", ["r8"])
        yield "movzx", integer("movzx", size, [], f"movzx {a}, byte ptr [rsi]", ["r8"])
        yield "movsx", integer("movsx", size, [], f"movsx {a}, r9b", ["r8"])
        yield "lea", integer("lea", size, [], f"lea {a}, [r9 + r10*4 - 7]", ["r8"])
        for name in {2: ["cbw", "cwd"], 4: ["cwde", "cdq"], 8: ["cdqe", "cqo"]}[size]:
            yield name, integer(name, size, [], name, ["rax", "rdx"])
        if size == 2:
            continue
        yield "bswap", integer("bswap", size, [], f"bswap {a}", ["r8"])
        for name in ["andn", "pdep", "pext"]:
            yield name, integer(name, size, [], f"{name} {a}, {b}, {c}", ["r8"])
        for name in ["bextr", "bzhi", "shlx", "sarx", "shrx"]:
            yield name, integer(name, size, [], f"{name} {a}, {b}, {c}", ["r8"])
            yield name, integer(f"{name}_memory", size, [], f"{name} {a}, {memory}, {c}", ["r8"])
        for name in ["blsr", "blsmsk", "blsi"]:
            yield name, integer(name, size, [], f"{name} {a}, {b}", ["r8"])
        yield "mulx", integer("mulx", size, [], f"mulx {a}, {b}, {c}", ["r8", "r9"])
        yield "rorx", integer("rorx", size, [], f"rorx {a}, {b}, 13", ["r8"])
        for name in ["adcx", "adox"]:
            yield name, integer(name, size, [], f"{name} {a}, {b}", ["r8"])
        for from_, register in [(1, "r9b"), (2, "r9w"), (4, "r9d"), (8, "r9")]:
            if size == 4 and from_ < 8 or size == 8 and from_ in (1, 8):
                yield "crc32", integer(f"crc32_from_{from_}", size, [], f"crc32 {a}, {register}", ["r8"])
    yield "movsxd", integer("movsxd", 8, [], "movsxd r8, r9d", ["r8"])
    for name in ["clc", "stc", "cmc", "lahf"]:
        yield name, integer(name, 8, [], name, ["rax"])
    yield "sahf", integer("sahf", 8, [], "sahf", ["rax"])
    yield "xlat", integer("xlat", 1, ["push rbx", "mov rbx, rsi", "and eax, 15"], "xlat", ["rax"]).replace("\\n\\tret", "\\n\\tpop rbx\\n\\tret")
    for size, letter in [(1, "b"), (2, "w"), (4, "d"), (8, "q")]:
        # Addresses are different each time, so they only count as distances from the start of the buffer.
        setup = ["mov r10, rdi", "mov r9, rsi", "and ecx, 7", "lea rdi, [rsi + 32]"]
        distances = ["sub rsi, r9", "sub r8, r9"]
        for name, prefixes in [("movs", ["", "rep "]), ("stos", ["", "rep "]), ("lods", [""]), ("cmps", ["", "repe ", "repne "]), ("scas", ["", "repe ", "repne "])]:
            for prefix in prefixes:
                text = f"{prefix}{name}{letter}\\n\\tmov r8, rdi\\n\\tmov rdi, r10"
                yield name, integer(f"{prefix.strip()}{name}", size, setup, text, ["rcx", "rsi", "r8", "rax"], distances)
                if name == "movs" and prefix:
                    # Onto itself: each step reads what an earlier one has written.
                    yield name, integer("rep_movs_near", size, [*setup, "lea rdi, [rsi + 3]"], text, ["rcx", "rsi", "r8", "rax"], distances)
                if name in ("movs", "stos"):
                    yield name, integer(f"{prefix.strip()}{name}_down", size, [*setup, "add rsi, 64", "add rdi, 64"], f"std\\n\\t{prefix}{name}{letter}\\n\\tcld\\n\\tmov r8, rdi\\n\\tmov rdi, r10", ["rcx", "rsi", "r8", "rax"], distances)


def main():
    if "--integer" in sys.argv:
        wanted = {a for a in sys.argv[1:] if a not in ("--integer", "--undefined")}
        print("// Written by tools/instructions.py --integer.\n")
        for name, text in integers():
            if not wanted or name in wanted:
                print(text)
        return
    wanted = set(sys.argv[1:])
    print("// Written by tools/instructions.py.\n")
    seen = set()
    for entry in rows():
        for name, operands, form, wide, is_long in variants(entry):
            if SKIPPED.search(name) or (wanted and name not in wanted and name.removeprefix("v") not in wanted):
                continue
            # `?` names a register only if the other operand is one, too.
            for in_memory in (False, True):
                own = [o for o in operands if not (o[0] == "?" and in_memory)]
                if in_memory and own and own[0][0] == "?":
                    continue
                if not in_memory and any(o[0] == "M" for o in own):
                    continue
                for immediate in choose(IMMEDIATES, name) if any(o[0] == "I" for o in own) else [None]:
                    text = function(name, own, form, wide, is_long, in_memory, immediate)
                    if text and text.split()[2] not in seen:
                        seen.add(text.split()[2])
                        print(text)


main()
