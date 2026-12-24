#!/usr/bin/env python3
"""Writes a C file with one function for each form of the ARM64 instructions on general registers, or, with
--vectors, of those on vector registers and floating-point numbers.

    tools/arm64_instructions.py [--seed N] [--vectors] > /tmp/instructions.c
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


def vector(code, bits=8, others=()):
    """`code` works on v0 to v3, which come from the first two buffers. What it leaves in v0 and v1 goes to
    the third. The buffers have edge cases for lanes of `bits` bits. `others` are more registers it writes."""
    name = f"v{next(count)}"
    more = "".join(f', "{r}"' for r in others)
    out.append(f"//@ void {name} u{bits}* u{bits}* u{bits}*")
    out.append(f'void {name}(u8 *p, u8 *q, u8 *r) {{ __asm__("ldp q0, q1, [%0]\\n\\tldp q2, q3, [%1]\\n\\t{code}\\n\\tstp q0, q1, [%2]" : : "r"(p), "r"(q), "r"(r) : "cc", "memory", "v0", "v1", "v2", "v3", "x9"{more}); }}')


def numbers(code, bits, shape=""):
    """The same with floating-point numbers of `bits` bits, two thirds of which are special.

    If two operands of an operation are NaNs, a compiler may swap them, which decides what the result is. So
    there is only one NaN at a time, except for numbers of 16 bits, where the output says which one it takes.
    For instructions with several operands, `shape` says what is in v0 then, and there is a second function
    that has any number of NaNs, but only looks at whether the result is one."""
    checks = [("", 1 if bits == 16 else 0)]
    if shape and bits > 16:
        checks.append((f"\\n\\tfcmeq v3.{shape}, v0.{shape}, v0.{shape}\\n\\tand v0.16b, v0.16b, v3.16b", 1))
    for after, many in checks:
        name = f"f{next(count)}"
        out.append(f"//@ void {name} u8* u8* u8*")
        out.append(f'void {name}(u8 *p, u8 *q, u8 *r) {{ u64 v[8]; pick{bits}((void *)v, p, q, {many}); __asm__("ldp q0, q1, [%0]\\n\\tldp q2, q3, [%0, #32]\\n\\t{code}{after}\\n\\tstp q0, q1, [%1]" : : "r"(v), "r"(r) : "cc", "memory", "v0", "v1", "v2", "v3", "x9"); }}')


def structure(code):
    """`code` moves v0 to v3 from or to memory at %0, and %1 is a small number. Its base ends up in the result."""
    name = f"s{next(count)}"
    out.append(f"//@ u64 {name} u8* u8* u8")
    after = "" if code.startswith("ld") else "ldp q0, q1, [%0]\\n\\tldp q2, q3, [%0, #32]"
    out.append(f'u64 {name}(u8 *p, u8 *q, u8 k) {{ u8 *start = p; u64 i = k & 7; __asm__("ldp q0, q1, [%2]\\n\\tldp q2, q3, [%2, #32]\\n\\t{code}\\n\\tstp q0, q1, [%2]\\n\\tstp q2, q3, [%2, #32]" : "+&r"(p) : "r"(i), "r"(q) : "memory", "v0", "v1", "v2", "v3"); return p - start; }}')


LETTERS = {8: "b", 16: "h", 32: "s", 64: "d"}
SMALL = ["8b", "16b", "4h", "8h", "2s", "4s"]
EVERY = SMALL + ["2d"]
WORDS = SMALL[2:]
FLOATS = [("4h", 16), ("8h", 16), ("2s", 32), ("4s", 32), ("2d", 64)]
WIDER = {"8b": "8h", "16b": "8h", "4h": "4s", "8h": "4s", "2s": "2d", "4s": "2d"}
PAIRED = {"8b": "4h", "16b": "8h", "4h": "2s", "8h": "4s", "2s": "1d", "4s": "2d"}

# Zeros, halves, whole numbers at the limits of integers, the largest and smallest numbers, infinities, and
# NaNs: quiet ones, one with a sign, some that say more, and signaling ones.
SPECIAL = {
    16: "0 8000 3800 b800 3e00 be00 4100 c100 3c00 bc00 4000 4248 3555 7800 f800 77ff 7bff fbff 5bff 6400 400 1 8001 3ff 200 100 7c00 fc00 7e00 fe00 7e55 7d01 fd23",
    32: "0 80000000 3f000000 bf000000 3fc00000 bfc00000 40200000 c0200000 3f800000 bf800000 40000000 40490fdb 3eaaaaab 4f000000 cf000000 4effffff 7f7fffff ff7fffff 4b000001 5f800000 800000 1 80000001 7fffff 477ff000 33000001 7f800000 ff800000 7fc00000 ffc00000 7fc12345 7f800001 ff812345",
    64: "0 8000000000000000 3fe0000000000000 bfe0000000000000 3ff8000000000000 bff8000000000000 4004000000000000 c004000000000000 3ff0000000000000 bff0000000000000 4000000000000000 400921fb54442d18 3fd5555555555555 43e0000000000000 c3e0000000000000 41dfffffffc00000 7fefffffffffffff ffefffffffffffff 47f0000000000001 43f0000000000000 10000000000000 1 8000000000000001 fffffffffffff 3690000000000001 40effe0000000000 7ff0000000000000 fff0000000000000 7ff8000000000000 fff8000000000000 7ff8123456789abc 7ff0000000000001 fff0123456789abc",
}


def suffix(shape):
    return LETTERS[bits_of(shape)]


def bits_of(shape):
    return {"b": 8, "h": 16, "s": 32, "d": 64}[shape[-1]]


def all_of(shape):
    """The shape of the registers that `shape` is the upper or lower half of, or all of."""
    return {8: "16b", 16: "8h", 32: "4s", 64: "2d"}[bits_of(shape)]


def second(op, shape):
    """The name of an instruction that uses the upper half of a register if `shape` fills one."""
    return op + ("2" if shape == all_of(shape) else "")


def write_integers(rng):
    for op in "shadd srhadd shsub smax smin sabd saba smaxp sminp uhadd urhadd uhsub umax umin uabd uaba umaxp uminp mla mul mls".split():
        for t in SMALL:
            vector(f"{op} v0.{t}, v1.{t}, v2.{t}", bits_of(t))
    for op in "sqadd sqsub cmgt cmge sshl sqshl srshl sqrshl add cmtst addp uqadd uqsub cmhi cmhs ushl uqshl urshl uqrshl sub cmeq".split():
        # Distances are small numbers, whatever the size of the lanes.
        for t in EVERY:
            vector(f"{op} v0.{t}, v1.{t}, v2.{t}", bits_of(t))
            if "shl" in op:
                vector(f"movi v3.16b, #{rng.choice([7, 31, 63])}\\n\\tand v3.16b, v3.16b, v2.16b\\n\\tneg v2.16b, v3.16b\\n\\t{op} v0.{t}, v1.{t}, v2.{t}\\n\\t{op} v1.{t}, v1.{t}, v3.{t}", bits_of(t))
        if op != "addp":
            for bits, c in LETTERS.items():
                if c == "d" or op[1:3] in ("qa", "qs", "qr"):
                    vector(f"{op} {c}0, {c}1, {c}2", bits)
    vector("cmeq v0.16b, v1.16b, v1.16b")
    vector("sub v0.4s, v1.4s, v1.4s", 32)
    for op in ("sqdmulh", "sqrdmulh", ".arch_extension rdma\\n\\tsqrdmlah", ".arch_extension rdma\\n\\tsqrdmlsh"):
        for t in WORDS:
            vector(f"{op} v0.{t}, v1.{t}, v2.{t}", bits_of(t))
            vector(f"{op} v0.{t}, v1.{t}, v2.{suffix(t)}[{rng.randrange(128 // bits_of(t))}]", bits_of(t))
        for bits in (16, 32):
            c = LETTERS[bits]
            vector(f"{op} {c}0, {c}1, {c}2", bits)
            vector(f"{op} {c}0, {c}1, v2.{c}[{rng.randrange(128 // bits)}]", bits)
    for op in "and bic orr orn eor bsl bit bif pmul".split():
        for t in SMALL[:2]:
            vector(f"{op} v0.{t}, v1.{t}, v2.{t}")
    for op in ("sdot", "udot"):
        for t, u in (("2s", "8b"), ("4s", "16b")):
            vector(f".arch_extension dotprod\\n\\t{op} v0.{t}, v1.{u}, v2.{u}")
            vector(f".arch_extension dotprod\\n\\t{op} v0.{t}, v1.{u}, v2.4b[{rng.randrange(4)}]")
    # One operand.
    for op, shapes in (("rev64", SMALL), ("rev32", SMALL[:4]), ("rev16", SMALL[:2]), ("cls", SMALL), ("clz", SMALL), ("cnt", SMALL[:2]), ("mvn", SMALL[:2]), ("rbit", SMALL[:2])):
        for t in shapes:
            vector(f"{op} v0.{t}, v1.{t}", bits_of(t))
    for op in ("saddlp", "sadalp", "uaddlp", "uadalp"):
        for t in SMALL:
            vector(f"{op} v0.{PAIRED[t]}, v1.{t}", bits_of(t))
    for op in ("suqadd", "usqadd", "sqabs", "sqneg", "abs", "neg"):
        for t in EVERY:
            vector(f"{op} v0.{t}, v1.{t}", bits_of(t))
        for bits, c in LETTERS.items():
            if c == "d" or "q" in op:
                vector(f"{op} {c}0, {c}1", bits)
    for op in ("cmgt", "cmge", "cmeq", "cmle", "cmlt"):
        for t in EVERY:
            vector(f"{op} v0.{t}, v1.{t}, #0", bits_of(t))
        vector(f"{op} d0, d1, #0", 64)
    for op in ("xtn", "sqxtn", "uqxtn", "sqxtun"):
        for t in SMALL:
            vector(f"{second(op, t)} v0.{t}, v1.{WIDER[t]}", bits_of(t) * 2)
        for bits in (8, 16, 32) if op != "xtn" else ():
            vector(f"{op} {LETTERS[bits]}0, {LETTERS[bits * 2]}1", bits * 2)
    for t in SMALL:
        vector(f"{second('shll', t)} v0.{WIDER[t]}, v1.{t}, #{bits_of(t)}", bits_of(t))
    for op in ("addv", "saddlv", "uaddlv", "smaxv", "umaxv", "sminv", "uminv"):
        for t in ("8b", "16b", "4h", "8h", "4s"):
            c = LETTERS[bits_of(t) * (2 if "l" in op else 1)]
            vector(f"{op} {c}0, v1.{t}", bits_of(t))
    vector("addp d0, v1.2d", 64)
    # Operands and results of different sizes.
    for op in "saddl ssubl sabal sabdl smlal smlsl smull uaddl usubl uabal uabdl umlal umlsl umull".split():
        for t in SMALL:
            vector(f"{second(op, t)} v0.{WIDER[t]}, v1.{t}, v2.{t}", bits_of(t))
            if "ml" in op or "mul" in op:
                if bits_of(t) > 8:
                    vector(f"{second(op, t)} v0.{WIDER[t]}, v1.{t}, v2.{suffix(t)}[{rng.randrange(128 // bits_of(t))}]", bits_of(t))
    for op in ("saddw", "ssubw", "uaddw", "usubw"):
        for t in SMALL:
            vector(f"{second(op, t)} v0.{WIDER[t]}, v1.{WIDER[t]}, v2.{t}", bits_of(t))
    for op in ("addhn", "subhn", "raddhn", "rsubhn"):
        for t in SMALL:
            vector(f"{second(op, t)} v0.{t}, v1.{WIDER[t]}, v2.{WIDER[t]}", bits_of(t) * 2)
    for op in ("sqdmlal", "sqdmlsl", "sqdmull"):
        for t in WORDS:
            vector(f"{second(op, t)} v0.{WIDER[t]}, v1.{t}, v2.{t}", bits_of(t))
            vector(f"{second(op, t)} v0.{WIDER[t]}, v1.{t}, v2.{suffix(t)}[{rng.randrange(128 // bits_of(t))}]", bits_of(t))
        for bits in (16, 32):
            c, d = LETTERS[bits], LETTERS[bits * 2]
            vector(f"{op} {d}0, {c}1, {c}2", bits)
            vector(f"{op} {d}0, {c}1, v2.{c}[{rng.randrange(128 // bits)}]", bits)
    for t in SMALL[:2]:
        vector(f"{second('pmull', t)} v0.8h, v1.{t}, v2.{t}")
    vector(".arch_extension crypto\\n\\tpmull v0.1q, v1.1d, v2.1d", 64)
    vector(".arch_extension crypto\\n\\tpmull2 v0.1q, v1.2d, v2.2d", 64)
    for op in ("mul", "mla", "mls"):
        for t in WORDS:
            for index in {0, rng.randrange(128 // bits_of(t))}:
                vector(f"{op} v0.{t}, v1.{t}, v2.{suffix(t)}[{index}]", bits_of(t))
    # Shifts by a constant: the ends of what is possible, and something in between.
    for op in "sshr ushr ssra usra srshr urshr srsra ursra sri".split():
        for t in EVERY:
            for n in (1, rng.randrange(2, bits_of(t)), bits_of(t)):
                vector(f"{op} v0.{t}, v1.{t}, #{n}", bits_of(t))
        for n in (1, rng.randrange(2, 64), 64):
            vector(f"{op} d0, d1, #{n}", 64)
    for op in "shl sli sqshl uqshl sqshlu".split():
        for t in EVERY:
            for n in (0, rng.randrange(1, bits_of(t)), bits_of(t) - 1):
                vector(f"{op} v0.{t}, v1.{t}, #{n}", bits_of(t))
        for bits, c in LETTERS.items():
            if c == "d" or "q" in op:
                for n in (0, rng.randrange(1, bits), bits - 1):
                    vector(f"{op} {c}0, {c}1, #{n}", bits)
    for op in "shrn rshrn sqshrn sqrshrn uqshrn uqrshrn sqshrun sqrshrun".split():
        for t in SMALL:
            for n in (1, rng.randrange(2, bits_of(t)), bits_of(t)):
                vector(f"{second(op, t)} v0.{t}, v1.{WIDER[t]}, #{n}", bits_of(t) * 2)
        for bits in (8, 16, 32) if "q" in op else ():
            for n in (1, bits):
                vector(f"{op} {LETTERS[bits]}0, {LETTERS[bits * 2]}1, #{n}", bits * 2)
    for op in ("sshll", "ushll"):
        for t in SMALL:
            for n in (0, rng.randrange(1, bits_of(t))):
                vector(f"{second(op, t)} v0.{WIDER[t]}, v1.{t}, #{n}", bits_of(t))


def write_moves(rng):
    for bits, c in LETTERS.items():
        lanes = 128 // bits
        some = lambda: rng.randrange(lanes)
        w = "x" if bits == 64 else "w"
        for t in EVERY:
            if bits_of(t) == bits:
                vector(f"dup v0.{t}, v1.{c}[{some()}]", bits)
                vector(f"fmov x9, d2\\n\\tdup v0.{t}, {w}9", bits)
                for op in ("zip1", "zip2", "uzp1", "uzp2", "trn1", "trn2"):
                    vector(f"{op} v0.{t}, v1.{t}, v2.{t}", bits)
        for index in sorted({0, lanes - 1, some()}):
            vector(f"mov {c}0, v1.{c}[{index}]", bits)
            vector(f"mov v0.{c}[{index}], v1.{c}[{some()}]", bits)
            vector(f"fmov x9, d2\\n\\tmov v0.{c}[{index}], {w}9", bits)
            vector(f"umov {w}9, v1.{c}[{index}]\\n\\tfmov d0, x9", bits)
            for x in "wx" if bits < 32 else "x" if bits == 32 else "":
                vector(f"smov {x}9, v1.{c}[{index}]\\n\\tfmov d0, x9", bits)
    for t, n in (("8b", 8), ("16b", 16)):
        for index in sorted({0, 1, n // 2, n - 1, rng.randrange(n)}):
            vector(f"ext v0.{t}, v1.{t}, v2.{t}, #{index}")
        for op, size in itertools.product(("tbl", "tbx"), (1, 2, 3, 4)):
            # Most bytes should be in the table. The last register goes around to the first one.
            for limit in ("#0x1f", "#0x7f"):
                vector(f"movi v2.16b, {limit}\\n\\tand v2.16b, v2.16b, v1.16b\\n\\t{op} v0.{t}, {{v0.16b{''.join(f', v{k}.16b' for k in range(1, size))}}}, v2.{t}")
        vector(f"mov v31.16b, v1.16b\\n\\tmov v0.16b, v3.16b\\n\\ttbl v0.{t}, {{v31.16b, v0.16b}}, v2.{t}")
        vector(f"mov v0.{t}, v1.{t}")
        vector(f"movi v0.{t}, #{rng.randrange(256)}")
    for t in ("4h", "8h", "2s", "4s"):
        for op, shift in itertools.product(("movi", "mvni", "orr", "bic"), range(0, bits_of(t), 8)):
            vector(f"{op} v0.{t}, #{rng.randrange(1, 256)}, lsl #{shift}")
    for op, t, shift in itertools.product(("movi", "mvni"), ("2s", "4s"), (8, 16)):
        vector(f"{op} v0.{t}, #{rng.randrange(256)}, msl #{shift}")
    vector("movi d0, #0xff00ff0000ffff00")
    vector("movi v0.2d, #0xff0000ffffff00ff")
    for t, bits in FLOATS:
        for k in ("1.0", "-0.5", "31.0", "0.1328125"):
            vector(f"{'.arch_extension fp16' if bits == 16 else ''}\\n\\tfmov v0.{t}, #{k}")


def write_numbers(rng):
    half = lambda bits: ".arch_extension fp16\\n\\t" if bits == 16 else ""
    three = "fadd fsub fmul fdiv fabd fmulx fmax fmin fmaxnm fminnm fcmeq fcmge fcmgt facge facgt frecps frsqrts".split()
    pairs = "faddp fmaxp fminp fmaxnmp fminnmp".split()
    one = "fabs fneg fsqrt frintn frintm frintp frintz frinta frintx frinti frecpe frsqrte".split()
    to_integers = [f"fcvt{mode}{sign}" for mode in "nmpaz" for sign in "su"]
    from_integers = ["scvtf", "ucvtf"]
    for t, bits in FLOATS:
        c, h = LETTERS[bits], half(bits)
        for op in three + pairs + ["fmla", "fmls"]:
            numbers(f"{h}{op} v0.{t}, v1.{t}, v2.{t}", bits, t)
        for op in ("fmul", "fmulx", "fmla", "fmls"):
            for index in {0, rng.randrange(128 // bits)}:
                numbers(f"{h}{op} v0.{t}, v1.{t}, v2.{c}[{index}]", bits, t)
        for op in one + to_integers:
            numbers(f"{h}{op} v0.{t}, v1.{t}", bits)
        for op in from_integers:
            vector(f"{h}{op} v0.{t}, v1.{t}", bits)
            for n in (1, rng.randrange(2, bits), bits):
                vector(f"{h}{op} v0.{t}, v1.{t}, #{n}", bits)
        for op, n in itertools.product(("fcvtzs", "fcvtzu"), (1, rng.randrange(2, bits), bits)):
            numbers(f"{h}{op} v0.{t}, v1.{t}, #{n}", bits)
        for op in ("fcmgt", "fcmge", "fcmeq", "fcmle", "fcmlt"):
            numbers(f"{h}{op} v0.{t}, v1.{t}, #0.0", bits)
        if t in ("4h", "8h", "4s"):
            for op in ("fmaxv", "fminv", "fmaxnmv", "fminnmv"):
                numbers(f"{h}{op} {c}0, v1.{t}", bits, "4s")
    for bits in (16, 32, 64):
        c, h = LETTERS[bits], half(bits)
        full = {16: "8h", 32: "4s", 64: "2d"}[bits]
        for op in "fadd fsub fmul fnmul fdiv fmax fmin fmaxnm fminnm".split() + three[4:6] + three[10:]:
            numbers(f"{h}{op} {c}0, {c}1, {c}2", bits, full)
        for op in ("fmul", "fmulx", "fmla", "fmls"):
            for index in {0, rng.randrange(128 // bits)}:
                numbers(f"{h}{op} {c}0, {c}1, v2.{c}[{index}]", bits, full)
        for op in ("fmadd", "fmsub", "fnmadd", "fnmsub"):
            numbers(f"{h}{op} {c}0, {c}1, {c}2, {c}3", bits, full)
        for op in pairs:
            numbers(f"{h}{op} {c}0, v1.2{c}", bits, full)
        for op in one + ["fmov", "frecpx"] + to_integers:
            numbers(f"{h}{op} {c}0, {c}1", bits)
        for op in from_integers:
            vector(f"{h}{op} {c}0, {c}1", bits)
            for n in (1, bits):
                vector(f"{h}{op} {c}0, {c}1, #{n}", bits)
        # The processor clears all bits above the result, but qemu 8.2 leaves the sign in bits 16 to 31.
        only = "\\n\\tfmov h0, h0" if bits == 16 else ""
        for op, n in itertools.product(("fcvtzs", "fcvtzu"), (1, bits)):
            numbers(f"{h}{op} {c}0, {c}1, #{n}{only}", bits)
        for op in ("fcmgt", "fcmge", "fcmeq", "fcmle", "fcmlt"):
            numbers(f"{h}{op} {c}0, {c}1, #0.0", bits)
        for w, whole in (("w", 32), ("x", 64)):
            for op in to_integers:
                numbers(f"{h}{op} {w}9, {c}1\\n\\tfmov d0, x9", bits)
            for op, n in itertools.product(("fcvtzs", "fcvtzu"), (1, rng.randrange(2, whole), whole)):
                numbers(f"{h}{op} {w}9, {c}1, #{n}\\n\\tfmov d0, x9", bits)
            for op in from_integers:
                vector(f"{h}fmov x9, d1\\n\\t{op} {c}0, {w}9", whole)
                for n in (1, whole):
                    vector(f"{h}fmov x9, d1\\n\\t{op} {c}0, {w}9, #{n}", whole)
        for test in (f"fcmp {c}1, {c}2", f"fcmpe {c}1, #0.0", f"fcmp {c}1, {c}2\\n\\tfccmp {c}2, {c}3, #{rng.randrange(16)}, {rng.choice(CONDITIONS)}"):
            for condition in CONDITIONS:
                numbers(f"{h}{test}\\n\\tcset x9, {condition}\\n\\tfcsel {c}0, {c}1, {c}3, {condition}\\n\\tfmov d1, x9", bits)
        numbers(f"{h}fmov {c}0, #-1.75", bits)
    numbers(".arch_extension fp16\\n\\tfmov w9, h1\\n\\tfmov h0, w9", 16)
    # Between formats.
    for to, whole, narrow, bits in (("4h", "4s", "4h", 16), ("2s", "2d", "2s", 32)):
        full = all_of(narrow)
        numbers(f"fcvtl v0.{whole}, v1.{narrow}", bits)
        numbers(f"fcvtl2 v0.{whole}, v1.{full}", bits)
        numbers(f"fcvtn v0.{narrow}, v1.{whole}", bits * 2)
        numbers(f"fcvtn2 v0.{full}, v1.{whole}", bits * 2)
    numbers("fcvtxn v0.2s, v1.2d", 64)
    numbers("fcvtxn2 v0.4s, v1.2d", 64)
    numbers("fcvtxn s0, d1", 64)
    for a, b in itertools.permutations((16, 32, 64), 2):
        numbers(f"fcvt {LETTERS[a]}0, {LETTERS[b]}1", b)
    for op in ("urecpe", "ursqrte"):
        for t in ("2s", "4s"):
            vector(f"{op} v0.{t}, v1.{t}", 32)
    for op in ("fmlal", "fmlsl", "fmlal2", "fmlsl2"):
        for t, u in (("2s", "2h"), ("4s", "4h")):
            numbers(f".arch_extension fp16fml\\n\\t{op} v0.{t}, v1.{u}, v2.{u}", 16)
            numbers(f".arch_extension fp16fml\\n\\t{op} v0.{t}, v1.{u}, v2.h[{rng.randrange(8)}]", 16)


def write_structures(rng):
    names = lambda size, t: "{" + ", ".join(f"v{k}.{t}" for k in range(size)) + "}"
    for op, size in itertools.product(("ld", "st"), (1, 2, 3, 4)):
        for t in EVERY + ["1d"]:
            for registers in (1, 2, 3, 4) if size == 1 else (size,) if t != "1d" else ():
                total = registers * (16 if t == all_of(t) else 8)
                where = rng.sample(["[%0]", "[%0], %1", f"[%0], #{total}"], 3 if size > 1 else 1)
                for w in where:
                    structure(f"{op}{size} {names(registers, t)}, {w}")
        for bits, c in LETTERS.items():
            for index in sorted({0, 128 // bits - 1, rng.randrange(128 // bits)}):
                for w in ("[%0]", "[%0], %1", f"[%0], #{size * bits // 8}"):
                    structure(f"{op}{size} {names(size, c)}[{index}], {w}")
    for size in (1, 2, 3, 4):
        for t in EVERY + ["1d"]:
            for w in ("[%0]", "[%0], %1", f"[%0], #{size * bits_of(t) // 8}"):
                structure(f"ld{size}r {names(size, t)}, {w}")


def write_cryptography(rng):
    aes, sha3, sm4 = ".arch_extension crypto\\n\\t", ".arch armv8.2-a+sha3\\n\\t", ".arch armv8.2-a+sm4\\n\\t"
    for op in ("aese", "aesd", "aesmc", "aesimc"):
        vector(f"{aes}{op} v0.16b, v1.16b")
    # Compilers put these next to each other, and round after round.
    vector(f"{aes}aese v0.16b, v1.16b\\n\\taesmc v0.16b, v0.16b\\n\\taese v0.16b, v2.16b\\n\\taesmc v0.16b, v0.16b\\n\\taese v0.16b, v3.16b")
    for op in ("sha1c", "sha1p", "sha1m"):
        vector(f"{aes}{op} q0, s1, v2.4s", 32)
    for op in ("sha256h", "sha256h2"):
        vector(f"{aes}{op} q0, q1, v2.4s", 32)
    for op in ("sha1su0", "sha256su1"):
        vector(f"{aes}{op} v0.4s, v1.4s, v2.4s", 32)
    for op in ("sha1su1", "sha256su0"):
        vector(f"{aes}{op} v0.4s, v1.4s", 32)
    vector(f"{aes}sha1h s0, s1", 32)
    # Six rounds, which would double in size with each if the output did not name what is used twice.
    rounds = "\\n\\t".join(f"mov v9.16b, v0.16b\\n\\tsha256h q0, q1, v{k}.4s\\n\\tsha256h2 q1, q9, v{k}.4s" for k in (2, 3, 2, 3, 2, 3))
    vector(f"{aes}{rounds}", 32, ["v9"])
    for op in ("sha512h", "sha512h2"):
        vector(f"{sha3}{op} q0, q1, v2.2d", 64)
    for op in ("sha512su1", "rax1"):
        vector(f"{sha3}{op} v0.2d, v1.2d, v2.2d", 64)
    vector(f"{sha3}sha512su0 v0.2d, v1.2d", 64)
    for op in ("eor3", "bcax"):
        vector(f"{sha3}{op} v0.16b, v1.16b, v2.16b, v3.16b")
    for n in (0, 1, rng.randrange(2, 63), 63):
        vector(f"{sha3}xar v0.2d, v1.2d, v2.2d, #{n}", 64)
    for op in ("sm3partw1", "sm3partw2", "sm4ekey"):
        vector(f"{sm4}{op} v0.4s, v1.4s, v2.4s", 32)
    vector(f"{sm4}sm4e v0.4s, v1.4s", 32)
    vector(f"{sm4}sm3ss1 v0.4s, v1.4s, v2.4s, v3.4s", 32)
    for op, index in itertools.product(("sm3tt1a", "sm3tt1b", "sm3tt2a", "sm3tt2b"), range(4)):
        vector(f"{sm4}{op} v0.4s, v1.4s, v2.s[{index}]", 32)


def write_vectors(rng):
    for bits, listed in SPECIAL.items():
        values = [f"0x{v}{'ull' if bits == 64 else ''}" for v in listed.split()]
        out.append(f"static const uint{bits}_t special{bits}[] = {{ {', '.join(values)} }};")
        lanes, fine = 512 // bits, {16: 10, 32: 23, 64: 52}[bits]
        # Without one bit of its exponent, a NaN is an ordinary number.
        out.append(f"""static __attribute__((noinline)) void pick{bits}(uint{bits}_t *to, const u8 *p, const u8 *q, int many) {{
    const uint{bits}_t *any = (const void *)q;
    for (int k = 0; k < {lanes}; k++) {{
        uint{bits}_t v = p[k] % 3 ? special{bits}[p[k] / 3 % {len(values)}] : any[k];
        if (!many && k != p[64] % {lanes} && (uint{bits}_t)(v << 1) > (uint{bits}_t)({(1 << (bits - 1)) - (1 << fine):#x}ull << 1)) v ^= (uint{bits}_t)1 << {bits - 2};
        to[k] = v;
    }}
}}""")
    write_integers(rng)
    write_moves(rng)
    write_numbers(rng)
    write_structures(rng)
    write_cryptography(rng)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--vectors", action="store_true", help="the instructions on vectors and floating-point numbers instead")
    options = parser.parse_args()
    rng = random.Random(options.seed)
    out.append("// Written by tools/arm64_instructions.py.\n#include <stdint.h>\ntypedef uint64_t u64; typedef uint8_t u8;")
    if options.vectors:
        write_vectors(rng)
        print("\n".join(out))
        return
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
