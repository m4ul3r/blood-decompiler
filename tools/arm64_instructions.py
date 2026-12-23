#!/usr/bin/env python3
"""Writes a C file with one function for each form of the ARM64 instructions on general registers.

    tools/arm64_instructions.py [--seed N] > /tmp/instructions.c
    tools/roundtrip.py --arch arm64 --builds "gcc -O1" TOOL /tmp/instructions.c

Compilers only use some instructions, and only in some ways. Here each form gets a function of its own,
so the round trip compares what the lifter thinks it does with what it does.
"""
import argparse
import itertools
import random

CONDITIONS = "eq ne hs lo mi pl vs vc hi ls ge lt gt le".split()
SHIFTS = ["lsl", "lsr", "asr"]
EXTENDS = "uxtb uxth uxtw uxtx sxtb sxth sxtw sxtx".split()

out = []
count = itertools.count()


def function(code, inputs="abc", extra="", result="r"):
    """`code` computes %x0 from up to three numbers in %x1 to %x3."""
    name = f"n{next(count)}"
    operands = ", ".join(f'"r"({v})' for v in inputs)
    out.append(f"//@ u64 {name} u64 u64 u64")
    out.append(f'u64 {name}(u64 a, u64 b, u64 c) {{ u64 r{" = c" if extra else ""}; __asm__("{code}" : "{"+" if extra else "="}&r"(r) : {operands} : "cc"); return {result}; }}')


def memory(code, pointer="u8", is_moved=False):
    """`code` moves %x0 from or to memory at %1. %x2 is a small index."""
    name = f"m{next(count)}"
    out.append(f"//@ u64 {name} {pointer}* u64 u8")
    result = "r ^ (u64)(p - start) * 3" if is_moved else "r"
    out.append(f'u64 {name}(u8 *p, u64 v, u8 k) {{ u8 *start = p; u64 r = v, i = k & 7; p += 64; __asm__("{code}" : "+&r"(r), "+&r"(p) : "r"(i), "r"(v * 3) : "cc", "memory", "x9", "x10"); return {result}; }}')


def bitmasks(rng, bits):
    """Numbers that logical instructions can have in them."""
    while True:
        size = rng.choice([s for s in (2, 4, 8, 16, 32, 64) if s <= bits])
        ones, turn = rng.randrange(1, size), rng.randrange(size)
        part = (1 << ones) - 1
        part = (part >> turn | part << (size - turn)) & ((1 << size) - 1)
        yield sum(part << at for at in range(0, bits, size))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=1)
    rng = random.Random(parser.parse_args().seed)
    out.append("// Written by tools/arm64_instructions.py.\n#include <stdint.h>\ntypedef uint64_t u64; typedef uint8_t u8;")
    for w, bits in (("w", 32), ("x", 64)):
        r, a, b, c = f"%{w}0", f"%{w}1", f"%{w}2", f"%{w}3"
        some = lambda: rng.choice([1, 3, 7, 8, 16, bits - 1, rng.randrange(1, bits)])
        for op in ("add", "sub", "and", "orr", "eor", "bic", "orn", "eon"):
            function(f"{op} {r}, {a}, {b}")
            for how in SHIFTS + (["ror"] if op not in ("add", "sub") else []):
                function(f"{op} {r}, {a}, {b}, {how} #{some()}")
        for op in ("add", "sub"):
            for how in EXTENDS[:3] + EXTENDS[4:7] + ([EXTENDS[3], EXTENDS[7]] if bits == 64 else []):
                m = b if how in ("uxtx", "sxtx") else "%w2"
                function(f"{op} {r}, {a}, {m}, {how} #{rng.randrange(5)}")
            for k in (0, 1, 4095, rng.randrange(4096)):
                function(f"{op} {r}, {a}, #{k}")
                function(f"{op} {r}, {a}, #{k}, lsl #12")
        masks = bitmasks(rng, bits)
        for op in ("and", "orr", "eor"):
            for _ in range(6):
                function(f"{op} {r}, {a}, #{next(masks):#x}")
        # Every condition after everything that sets the flags.
        setters = [f"cmp {a}, {b}", f"cmn {a}, {b}", f"tst {a}, {b}", f"cmp {a}, #{rng.randrange(1, 4096)}", f"cmn {a}, #{rng.randrange(1, 4096)}",
                   f"cmn {a}, #0", f"cmp {a}, #0", f"cmp {a}, {b}, lsl #3", f"cmn {a}, {b}, asr #2", f"bics {r}, {a}, {b}", f"negs {r}, {a}",
                   f"cmp {a}, {b}\\n\\tadcs {r}, {b}, {c}", f"cmp {b}, {c}\\n\\tsbcs {r}, {a}, {b}", f"cmp {a}, {b}\\n\\tngcs {r}, {c}",
                   f"cmp {a}, %w2, sxtb", f"cmn {a}, %w2, uxth #1", f"ands {r}, {a}, #{next(masks):#x}"]
        for setter, condition in itertools.product(setters, CONDITIONS):
            function(f"{setter}\\n\\tcset %w0, {condition}")
        for first, second in rng.sample(list(itertools.product(CONDITIONS, CONDITIONS)), 60):
            flags = rng.randrange(16)
            op = rng.choice(["ccmp", "ccmn"])
            other = rng.choice([c, f"#{rng.randrange(32)}"])
            function(f"cmp {a}, {b}\\n\\t{op} {b}, {other}, #{flags}, {first}\\n\\tcset %w0, {second}")
        for op in ("adc", "sbc"):
            function(f"cmp {a}, {b}\\n\\t{op} {r}, {b}, {c}")
            function(f"cmn {a}, {b}\\n\\t{op} {r}, {b}, {c}")
        for op in ("csel", "csinc", "csinv", "csneg"):
            for condition in rng.sample(CONDITIONS, 5):
                function(f"cmp {a}, {b}\\n\\t{op} {r}, {b}, {c}, {condition}")
        for condition in rng.sample(CONDITIONS, 4):
            function(f"cmp {a}, {b}\\n\\tcsetm {r}, {condition}")
            function(f"cmp {a}, {b}\\n\\tcinc {r}, {c}, {condition}")
            function(f"cmp {a}, {b}\\n\\tcneg {r}, {c}, {condition}")
        for op in ("sbfm", "ubfm"):
            for turn, last in [(0, 7), (0, 15), (0, bits - 1), (4, bits - 1), (bits - 4, bits - 5), (8, 15), (8, 23), (bits - 8, 7)] + [(rng.randrange(bits), rng.randrange(bits)) for _ in range(14)]:
                function(f"{op} {r}, {a}, #{turn}, #{last}")
        for turn, last in [(0, 7), (8, 15), (bits - 8, 7), (bits - 16, 15), (0, bits - 1)] + [(rng.randrange(bits), rng.randrange(bits)) for _ in range(14)]:
            function(f"bfm {r}, {a}, #{turn}, #{last}", extra="+")
        for _ in range(4):
            function(f"extr {r}, {a}, {b}, #{rng.randrange(bits)}")
            function(f"ror {r}, {a}, #{rng.randrange(bits)}")
        for op in ("lsl", "lsr", "asr", "ror", "udiv", "sdiv", "mul", "mneg"):
            function(f"{op} {r}, {a}, {b}")
        for op in ("madd", "msub"):
            function(f"{op} {r}, {a}, {b}, {c}")
        for op in ["rbit", "rev16", "rev", "clz", "cls", "neg", "mvn"] + (["rev32"] if bits == 64 else []):
            function(f"{op} {r}, {a}")
        for hw in range(bits // 16):
            k = rng.randrange(65536)
            function(f"movz {r}, #{k}, lsl #{hw * 16}")
            function(f"movn {r}, #{k}, lsl #{hw * 16}")
            function(f"movk {r}, #{k}, lsl #{hw * 16}", extra="+")
        # Branches that look at a register or at the flags.
        for op in ("cbz", "cbnz"):
            function(f"mov {r}, {b}\\n\\t{op} {a}, 1f\\n\\tadd {r}, {r}, {c}\\n1:")
        for op, at in itertools.product(("tbz", "tbnz"), sorted({0, 3, 7, 15, 31, bits - 1})):
            function(f"mov {r}, {b}\\n\\t{op} {'%x1' if at > 31 else '%w1'}, #{at}, 1f\\n\\tadd {r}, {r}, {c}\\n1:")
        for condition in CONDITIONS:
            function(f"mov {r}, {b}\\n\\tcmp {a}, {c}\\n\\tb.{condition} 1f\\n\\teor {r}, {r}, {c}\\n1:")
    for op in ("smaddl", "umaddl", "smsubl", "umsubl"):
        function(f"{op} %x0, %w1, %w2, %x3")
    for op in ("smull", "umull", "smnegl", "umnegl"):
        function(f"{op} %x0, %w1, %w2")
    for op in ("smulh", "umulh"):
        function(f"{op} %x0, %x1, %x2")
    for op, form in (("sxtb", "x"), ("sxth", "x"), ("sxtw", "x"), ("sxtb", "w"), ("sxth", "w"), ("uxtb", "w"), ("uxth", "w")):
        function(f"{op} %{form}0, %w1")
    # Memory: every size, every way to say where, loads with zeros and with the sign.
    sizes = [("b", "w", 1), ("h", "w", 2), ("", "w", 4), ("", "x", 8)]
    loads = [("ldr" + s, w, n) for s, w, n in sizes] + [("ldrsb", "w", 1), ("ldrsb", "x", 1), ("ldrsh", "w", 2), ("ldrsh", "x", 2), ("ldrsw", "x", 4)]
    stores = [("str" + s, w, n) for s, w, n in sizes]
    for op, w, size in loads + stores:
        after = "" if op.startswith("ld") else "\\n\\tldr %x0, [%1, #8]"
        memory(f"{op} %{w}0, [%1]{after}")
        memory(f"{op} %{w}0, [%1, #{size * rng.randrange(1, 5)}]{after}")
        memory(f"{op.replace('ldr', 'ldur').replace('str', 'stur')} %{w}0, [%1, #-{rng.randrange(1, 40)}]{after}")
        memory(f"{op} %{w}0, [%1, #{rng.randrange(-40, 40)}]!{after}", is_moved=True)
        memory(f"{op} %{w}0, [%1], #{rng.randrange(-40, 40)}{after}", is_moved=True)
        memory(f"{op} %{w}0, [%1, %x2]{after}")
        if size > 1:
            shift = size.bit_length() - 1
            memory(f"{op} %{w}0, [%1, %x2, lsl #{shift}]{after}")
            memory(f"{op} %{w}0, [%1, %w2, uxtw #{shift}]{after}")
        memory(f"{op} %{w}0, [%1, %w2, sxtw]{after}")
    for op, w, size in (("ldp", "w", 4), ("ldp", "x", 8), ("ldpsw", "x", 4), ("ldnp", "x", 8)):
        for where in ("[%1]", f"[%1, #{size * 2}]", f"[%1, #-{size * 3}]") + (() if op == "ldnp" else (f"[%1, #{size}]!", f"[%1], #-{size * 2}")):
            memory(f"{op} %{w}0, {w}9, {where}\\n\\tadd %x0, %x0, x9, lsl #1", is_moved="!" in where or "]," in where)
    for op, w, size in (("stp", "w", 4), ("stp", "x", 8), ("stnp", "x", 8)):
        for where in ("[%1]", f"[%1, #{size * 2}]") + (() if op == "stnp" else (f"[%1, #{size}]!", f"[%1], #-{size * 2}")):
            memory(f"{op} %{w}0, %{w}3, {where}", is_moved="!" in where or "]," in where)
    for s, w in (("b", "w"), ("h", "w"), ("", "w"), ("", "x")):
        for a, l in (("", ""), ("a", "l")):
            memory(f"1:\\tld{a}xr{s} {w}9, [%1]\\n\\tadd {w}10, {w}9, %{w}0\\n\\tst{l}xr{s} w9, {w}10, [%1]\\n\\tcbnz w9, 1b\\n\\tldr %x0, [%1]")
        memory(f"ldar{s} %{w}0, [%1]")
        memory(f"stlr{s} %{w}0, [%1]")
        for op in ("ldadd", "ldclr", "ldeor", "ldset", "ldsmax", "ldsmin", "ldumax", "ldumin", "swp"):
            memory(f".arch_extension lse\\n\\t{op}al{s} %{w}3, %{w}0, [%1]")
        memory(f".arch_extension lse\\n\\tldr{s} {w}9, [%1]\\n\\tcasal{s} {w}9, %{w}3, [%1]\\n\\tcas{s} %{w}0, %{w}3, [%1]")
    for w in "wx":
        memory(f"1:\\tldxp {w}9, {w}10, [%1]\\n\\tstxp w9, {w}10, %{w}3, [%1]\\n\\tcbnz w9, 1b\\n\\tldr %x0, [%1, #{4 if w == 'w' else 8}]", pointer="u64")
    print("\n".join(out))


main()
