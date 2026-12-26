import contextlib
import io
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

import check_types
import compare_objdump
import evalkit
import libm
import rebuild


def compile_c(path, code, *flags):
    subprocess.run(["gcc", "-fno-builtin", "-o", path, "-x", "c", "-", "-x", "none", *flags],
                   input=code, text=True, check=True)


class Libraries(unittest.TestCase):
    soname = "liboracle.so.1"

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix="oracle tests ")
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.original, cls.rebuilt = cls.root / "input.so", cls.root / "out.so"
        for value, path in enumerate((cls.original, cls.rebuilt), 1):
            compile_c(path, """
                #include <float.h>
                int answer(void) { return VALUE; }
                long double sinl(long double x) { return 1.L + VALUE * LDBL_EPSILON; }
                long double cosl(long double x) { return x == 1.L + LDBL_EPSILON ? VALUE : 0; }
                long double logl(long double x) { return VALUE == 1 ? __builtin_nanl("1") : __builtin_nanl("2"); }
                #if VALUE == 1
                long double floorl(long double x) { return x; }
                #endif
            """, "-shared", "-fPIC", f"-DVALUE={value}", f"-Wl,-soname,{cls.soname}")
        cls.program = cls.root / "usr/bin/probe"
        cls.program.parent.mkdir(parents=True)
        compile_c(cls.program, "extern int answer(void); int main(void) { return answer(); }", cls.original)

    def test_libm_keeps_extended_results_and_arguments(self):
        with contextlib.redirect_stdout(io.StringIO()) as log:
            status = libm.compare(self.original, self.rebuilt, ["sinl", "cosl", "logl", "floorl", "ceill"])
        self.assertEqual(status, 1)
        for name in ("sinl", "cosl", "floorl"):
            self.assertIn("DIFFERENT " + name, log.getvalue())
        self.assertIn("1 functions the same, 3 different, 1 skipped", log.getvalue())

    def test_no_callable_original_is_not_a_pass(self):
        with contextlib.redirect_stdout(io.StringIO()) as log:
            status = libm.compare(self.original, self.rebuilt, ["ceill"])
        self.assertNotEqual(status, 0)
        self.assertIn("0 functions the same, 0 different, 1 skipped", log.getvalue())

    def check_launch(self, machine, command):
        for expected, path in enumerate((self.original, self.rebuilt), 1):
            with tempfile.TemporaryDirectory(dir=self.root) as place:
                env = rebuild.launch(machine, str(self.root), self.soname, path, place, self.original)
                self.assertEqual(rebuild.run(command, env, ""), (expected, b""))

    def test_library_selected_by_soname_not_filename(self):
        self.check_launch(None, shlex.quote(str(self.program)))

    @unittest.skipUnless(shutil.which("qemu-" + os.uname().machine), "needs native-architecture QEMU")
    def test_guest_library_selected_by_soname(self):
        self.check_launch((None, "qemu-" + os.uname().machine, []), "probe.root")


class Addresses(unittest.TestCase):
    @unittest.skipUnless(os.uname().machine == "x86_64", "uses x86 code alignment")
    def test_odd_x86_debug_entry(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "odd.so"
            compile_c(path, 'asm(".text; .byte 0x90"); int odd(void) { return 5; }',
                      "-g", "-shared", "-nostdlib", "-falign-functions=1", "-Wl,-Ttext=0x1000")
            functions, _, _ = check_types.source_types(path)
            self.assertEqual(functions[0x1001][0], ("int", 32))
            self.assertNotIn(0x1000, functions)

    def test_thumb_selector_and_odd_x86_entry(self):
        code = "// Function: f @ 0x1000\nint f(void) { return 1; }\n"
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "header"
            binary.write_bytes(b"\x7fELF\x01\x01" + bytes(12) + b"\x28\x00")
            self.assertEqual(evalkit.definitions(binary, {0x1001}, code), (({"f": "0x1001"}, code), None))
            self.assertEqual(evalkit.definitions(binary, {0x1000, 0x1001}, code), (({"f": "0x1000"}, code), None))
            self.assertIsNone(evalkit.definitions(binary, {0x1003}, code)[0])
            binary.write_bytes(b"\x7fELF\x02\x01" + bytes(12) + b"\x3e\x00")
            self.assertIsNone(evalkit.definitions(binary, {0x1001}, code)[0])
            both = code + code.replace(" f", " g").replace("0x1000", "0x1001")
            self.assertEqual(evalkit.definitions(binary, {0x1000, 0x1001}, both),
                             (({"f": "0x1000", "g": "0x1001"}, both), None))


class Instructions(unittest.TestCase):
    def test_loop_count_register_is_not_padding(self):
        normal = compare_objdump.normal
        for name in ("loop", "loope", "loopne"):
            self.assertEqual(normal(f"addr32 {name}\t123a"), normal(f"addr32 {name} 0x123a"))
            self.assertNotEqual(normal(f"addr32 {name} 123a"), normal(f"{name} 123a"))
        self.assertEqual(normal("addr32 call 123a"), normal("call 0x123a"))

    @unittest.skipUnless(os.uname().machine == "x86_64", "uses x86-64 assembler")
    def test_assembled_conversions_cover_both_widths(self):
        script = Path(__file__).with_name("instructions.py")
        code = subprocess.check_output([sys.executable, script, "cvtsi2sd", "cvttsd2si"], text=True)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "conversions.o"
            compile_c(path, code, "-c")
            decoded = {" ".join(text.split()) for text in compare_objdump.intel_objdump(path).values()}
        for dest in ("r8d", "r8"):
            self.assertIn(f"cvttsd2si {dest},xmm1", decoded)
            self.assertIn(f"vcvttsd2si {dest},QWORD PTR [rsi]", decoded)
        for source in ("r9d", "r9", "DWORD PTR [rsi]", "QWORD PTR [rsi]"):
            self.assertIn(f"cvtsi2sd xmm0,{source}", decoded)
        for source in ("r10d", "r10", "DWORD PTR [rdx]", "QWORD PTR [rdx]"):
            self.assertIn(f"vcvtsi2sd xmm0,xmm1,{source}", decoded)


if __name__ == "__main__":
    unittest.main()
