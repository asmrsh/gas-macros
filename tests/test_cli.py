import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "bin/gas-macro"
HEADERS = ROOT / "include"
SOURCE = """# Run the rewrite against the macro package's own headers.
.ifndef DEMO_INC
.equ DEMO_INC, 1

.equ DEMO_ONE, 1
.equ DEMO_TWO, 2
.equ DEMO_THREE, 3
.equ DEMO_FOUR, 4
.equ DEMO_FIVE, 5
.equ DEMO_SIX, 6
.section .text.demo_one,"axG",@progbits,demo_one,comdat
.globl demo_one
demo_one:
    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00
    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00
    ret
.section .text.demo_two,"axG",@progbits,demo_two,comdat
.globl demo_two
demo_two:
    .byte 0x0f, 0x1f, 0x84, 0x00, 0x00, 0x00, 0x00, 0x00
    ret
.endif
"""


class MacroCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "demo.inc"
        self.file.write_text(SOURCE)

    def cli(self, mode, *args, succeeds=True):
        result = subprocess.run(
            [CLI, mode, self.file, "--json", *args], cwd=self.root,
            capture_output=True, text=True,
        )
        if succeeds:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        return result.stderr

    def test_tail_wrapper_preserves_its_api_annotation_and_relocation(self):
        contract = "# asmr-api: in: rdi | clobber: rax | ret: rax"
        source = '.include "gas-macros/elf.inc"\n.globl wrapper\n.gas_comdat wrapper\n'
        self.file.write_text(source + f"wrapper: {contract}\n    jmp target\n")
        result, = self.cli("apply", "--tail-jumps", "--only-rule", "gas_tail", "-I", HEADERS)["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"gas_tail": 1})
        self.assertIn(f"gas_tail wrapper, target {contract}\n", self.file.read_text())

    def test_suggested_macro_is_the_one_missing_from_the_installed_header(self):
        elf = self.root / ".asmr/include/gas-macros/elf.inc"
        elf.parent.mkdir(parents=True)
        elf.write_text((HEADERS / "gas-macros/elf.inc").read_text().split(".macro gas_tail", 1)[0] + ".endif\n")
        contract = "# asmr-api: in: rdi | clobber: rax | ret: rax"
        self.file.write_text('.include "gas-macros/elf.inc"\n' + "".join(
            f".globl wrapper_{i}\n.gas_comdat wrapper_{i}\nwrapper_{i}: {contract}\n    jmp target\n"
            for i in range(6)))
        options = ("--tail-jumps", "--only-rule", "gas_tail")
        self.assertEqual(self.cli("scan", "--installed-only", *options)["files"], [])
        candidate, = self.cli("scan", "--suggest-imports", "--diff", *options)["files"]
        self.assertEqual(candidate["required_imports"], ["gas-macros::gas_tail"])
        self.assertIn('+.include "asmr-reuse/gas-macros/gas_tail.inc"', candidate["diff"])

        branch = elf.with_name("test-branch.inc")
        branch.write_text(".macro gas_test_jz width, value, target\n"
                          "    test\\width\\() \\value, \\value\n    jz \\target\n.endm\n")
        self.file.write_text('.include "gas-macros/test-branch.inc"\n.text\n'
                             + "    testq %rax, %rax\n    jl .Lnegative\n" * 24 + ".Lnegative:\n    ret\n")
        candidate, = self.cli("scan", "--suggest-imports", "--only-rule", "gas_test_jl")["files"]
        self.assertEqual(candidate["required_imports"], ["gas-macros::gas_test_jl"])

    def test_cfi_runs_keep_offsets_on_the_original_instruction_boundaries(self):
        saved = "    .cfi_def_cfa_offset 16\n    .cfi_offset %rbp, -16\n"
        other = "    .cfi_def_cfa_offset 16\n    .cfi_offset %rbp, -8\n"
        offsets = "    .cfi_offset %rbx, -24\n    .cfi_offset %r12, -32\n    .cfi_offset %r13, -40\n"
        self.file.write_text(".text\n"
                             + "".join(f"routine_{i}:\n    .cfi_startproc\n    pushq %rbp\n"
                                       + saved + "    nop\n" + offsets
                                       + "    popq %rbp\n    ret\n    .cfi_endproc\n" for i in range(10))
                             + "untouched:\n    .cfi_startproc\n" + other + "    ret\n    .cfi_endproc\n")
        result, = self.cli("apply", "--cfi-runs", "--only-rule", "cfi_runs")["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"cfi_runs": 1})
        output = self.file.read_text()
        self.assertEqual(output.count("    pushq %rbp\n    gas_cfi_save\n    nop\n"), 10)
        self.assertEqual(output.count('    gas_cfi_offsets "%rbx, -24", "%r12, -32", "%r13, -40"\n'), 10)
        self.assertIn(other, output)
        self.assertEqual(self.cli("scan", "--cfi-runs")["files"], [])

    def test_exact_locked_compiler_definition_replaces_local_copy(self):
        self.file = self.file.with_suffix(".s")
        body = (HEADERS / "gas-macros/cfi.inc").read_text().split(".macro gas_cfi_push", 1)[1].split(".endm", 1)[0]
        definition = ".macro gas_cfi_push" + body + ".endm\n"
        source = definition + (".text\n.globl fixture\nfixture:\n    .cfi_startproc\n"
                               "    gas_cfi_push 16, r12, r13\n    popq %r13\n    popq %r12\n"
                               "    ret\n    .cfi_endproc\n.purgem gas_cfi_push\n")
        self.file.write_text(source)
        flags = ("--shared-compiler-macros", "--only-rule", "shared_compiler_macros")
        self.assertEqual(self.cli("scan", *flags)["files"], [])
        name = "gas-macros/gas_cfi_push"
        include = f"asmr-reuse/{name}.inc"
        header = self.root / ".asmr/include" / include
        header.parent.mkdir(parents=True)
        guard = "ASMR_REUSE_" + hashlib.sha256(b"gas-macros::gas_cfi_push").hexdigest()[:24]
        manifest = self.root / "asmr.reuse.lock"

        def install_locked(text):
            header.write_text(text)
            manifest.write_text(json.dumps({"files": [{"kind": "inc", "name": name,
                                                        "sha256": hashlib.sha256(text.encode()).hexdigest()}]}))

        wrapped = f".ifndef {guard}\n.equ {guard}, 1\n{definition}.endif\n"
        install_locked(wrapped.replace("pushq", "popq"))
        self.assertEqual(self.cli("scan", *flags)["files"], [])
        install_locked(wrapped)
        header.write_text(wrapped + "# not the locked file\n")
        self.assertIn("does not match asmr.reuse.lock", self.cli("apply", *flags, succeeds=False))
        self.assertEqual(self.file.read_text(), source)
        install_locked(wrapped)
        result, = self.cli("apply", *flags)["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["used_sparse_exports"], ["gas-macros::gas_cfi_push"])
        self.assertEqual(self.file.read_text(), source.replace(definition, f'.include "{include}"\n'))

    def test_cfi_stack_uses_one_unwind_directive_after_each_move(self):
        pair = ("    pushq %rbx\n    .cfi_def_cfa_offset 16\n"
                "    pushq %r12\n    .cfi_def_cfa_offset 24\n"
                "    popq %r12\n    .cfi_def_cfa_offset 16\n"
                "    popq %rbx\n    .cfi_def_cfa_offset 8\n")
        unusual = pair.replace("offset 24", "offset 32").replace("offset 8", "offset 24")
        commented = pair.replace("pushq %rbx", "pushq %rbx  # first saved register")
        self.file.write_text(".text\n" + "".join(
            f"routine_{i}:\n    .cfi_startproc\n{body}    ret\n    .cfi_endproc\n"
            for i, body in enumerate([pair] * 10 + [unusual, commented])
        ))
        result, = self.cli("apply", "--comments", "--cfi-runs", "--only-rule", "cfi_stack")["files"]
        self.assertEqual(result["rules"], {"cfi_stack": 1})
        self.assertTrue(result["verified"])
        source = self.file.read_text()
        self.assertEqual(source.count("    gas_cfi_push 16, rbx, r12\n"), 10)
        self.assertEqual(source.count("    gas_cfi_pop 16, r12, rbx\n"), 11)
        self.assertIn(unusual, source)
        self.assertIn("pushq %rbx  # first saved register", source)
        self.assertEqual(self.cli("scan", "--cfi-runs", "--only-rule", "cfi_stack")["files"], [])

    def test_data_runs_can_emit_fills_and_wide_zeros_without_truncation(self):
        wide = "    .quad 0x123456789abcdef0, 0x123456789abcdef0, 0x123456789abcdef0\n"
        self.file.write_text('.section .rodata\n'
                             '    .long 3144134277, 3144134277, 3144134277\n'
                             '.Lzeros:\n    .quad 0, 0, 0\n'
                             '.Lwide:\n' + wide)
        result, = self.cli("apply", "--data-runs", "--only-rule", "integer_data_runs")["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"integer_data_runs": 2})
        output = self.file.read_text()
        self.assertIn("    .fill 3, 4, 3144134277\n", output)
        self.assertIn(".Lzeros:\n    .zero 24\n", output)
        self.assertIn(wide, output)

    def test_repeated_tables_keep_labels_sections_and_distinct_writable_storage(self):
        row = "    .long 1779033703, 3144134277, 1013904242, 2773480762\n"
        mutable = '.section .data.writable,"aw",@progbits\n.Lwritable:\n' + row
        original = '.section .rodata.cst16,"aM",@progbits,16\n'
        original += "".join(f".p2align 4\n.Lconstant{i}:\n{row}" for i in range(5))
        original += mutable
        original += '.text\n    leaq .Lconstant0(%rip), %rax\n    leaq .Lconstant4(%rip), %rdx\n    ret\n'
        self.file.write_text(original)
        result, = self.cli("apply", "--repeat-data", "--net-positive")["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"repeated_data": 1})
        output = self.file.read_text()
        self.assertEqual(output.count("    gas_const_Lconstant0\n"), 5)
        self.assertEqual(output.count(row), 2)
        self.assertIn(mutable, output)
        for i in range(5):
            self.assertIn(f".p2align 4\n.Lconstant{i}:\n", output)
        self.assertIn("    leaq .Lconstant4(%rip), %rdx\n", output)
        self.assertEqual(self.cli("scan", "--repeat-data")["files"], [])

    def test_data_runs_pack_integer_rows_without_crossing_layout_boundaries(self):
        self.file.write_text(
            ".section .rodata\n.Lfirst:\n"
            "    .byte -1\n    .byte 0x20, +2\n"
            ".p2align 4\n.Lsecond:\n"
            "    .long 8\n    .long 0b100\n"
            "    .quad external\n    .quad 7\n    .quad 8\n"
            "    .byte 9 # units\n    .byte 10\n"
            "    .if 0\n    .byte 11\n    .byte 12\n    .endif\n"
        )
        result, = self.cli("apply", "--data-runs", "--only-rule", "integer_data_runs")["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"integer_data_runs": 3})
        output = self.file.read_text()
        self.assertIn("    .byte -1, 0x20, +2\n.p2align 4\n.Lsecond:\n", output)
        self.assertIn("    .long 8, 0b100\n    .quad external\n    .quad 7, 8\n", output)
        self.assertIn("    .byte 9 # units\n    .byte 10\n", output)
        self.assertIn("    .if 0\n    .byte 11\n    .byte 12\n    .endif\n", output)
        self.assertEqual(self.cli("scan", "--data-runs")["files"], [])

    def test_rust_call_aliases_keep_symbols_and_skip_public_or_indirect_calls(self):
        private = "_RNvNtCs20BMoXMH99Z_6blake35sse4117compress_in_place"
        public = "_RNvNtCs20BMoXMH99Z_6blake34sse217compress_in_place"
        data = [
            ".text\n",
            f".globl {public}\n",
            *(f"    callq {private}\n" for _ in range(4)),
            *(f"    callq {public}\n" for _ in range(3)),
            f"    callq *{private}@GOTPCREL(%rip)\n",
            f"{private}:\n    ret\n",
            f"{public}:\n    ret\n",
        ]
        self.file.write_text("".join(data))
        result, = self.cli("apply", "--rust-call-aliases", "--only-rule", "rust_call_aliases")["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"rust_call_aliases": 1})
        rewritten = self.file.read_text()
        self.assertEqual(rewritten.count("callq .Lrust_sse41_compress_in_place\n"), 4)
        self.assertEqual(rewritten.count(f"callq {public}\n"), 3)
        self.assertIn(f".Lrust_sse41_compress_in_place:\n{private}:\n", rewritten)
        self.assertIn(f"    callq *{private}@GOTPCREL(%rip)\n", rewritten)
        self.assertEqual(self.cli("scan", "--rust-call-aliases")["files"], [])

    def test_rust_declarations_preserve_alignment_section_kind_and_size(self):
        target = "_RNvNtCs20BMoXMH99Z_6blake35sse4117compress_in_place"
        source = []
        for i, (section, alignment) in enumerate(((".text", "4"), (".text.unlikely", ""),
                                                   (".text", "3"), (".text", "4"))):
            name = f"{target}_{i}" if i != 3 else "public_ffi_entry"
            if i == 3:
                source.append(f".globl {name}\n")
            source.append(f'.section {section}.{name},"ax",@progbits\n')
            if alignment:
                source.append(f"    .p2align {alignment}\n")
            source.append(f"    .type {name},@function\n{name}:\n    nop\n    ret\n"
                          f".Lend{i}:\n    .size {name}, .Lend{i}-{name}\n")
        other = f'.section .text.{target}_object,"ax",@progbits\n.type {target}_object,@object\n'
        self.file.write_text("".join(source) + other)
        result, = self.cli("apply", "--rust-declarations", "--net-positive")["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"rust_declarations": 1})
        rewritten = self.file.read_text()
        self.assertIn(f"gas_rust_section {target}_0\n", rewritten)
        self.assertIn(f"gas_rust_section {target}_1, none, .text.unlikely\n", rewritten)
        self.assertIn(f"gas_rust_section {target}_2, 3\n", rewritten)
        self.assertIn(".globl public_ffi_entry\n    gas_rust_section public_ffi_entry\n", rewritten)
        self.assertIn("gas_rust_size public_ffi_entry, .Lend3\n", rewritten)
        self.assertIn(other, rewritten)
        self.assertEqual(self.cli("scan", "--rust-declarations")["files"], [])

    def test_group_globals_preserves_comdat_and_named_relocations(self):
        header = r'''.macro .gas_comdat symbol
    .section .text.\symbol,"axG",@progbits,\symbol,comdat
.endm
'''
        entries = "".join(
            f".gas_comdat {name}\n.globl {name}\n{name}:\n    jmp {target}\n\n"
            for name, target in (("demo_first", "target_a"), ("demo_second", "target_b"),
                                 ("demo_third", "target_c"))
        )
        original = header + entries
        self.file.write_text(original)
        result, = self.cli("apply", "--globals", "--net-positive")["files"]
        self.assertEqual(result["rules"], {"globl_list": 1})
        self.assertTrue(result["verified"])
        rewritten = self.file.read_text()
        self.assertIn(".globl demo_first, demo_second, demo_third\n", rewritten)
        self.assertEqual(self.cli("scan", "--globals")["files"], [])

        layout = runpy.run_path(str(CLI))["elf_layout"]
        objects = []
        for i, source in enumerate((original, rewritten, rewritten.replace("jmp target_a", "jmp target_b"))):
            path = self.root / f"part-{i}.o"
            subprocess.run(["as", "-o", path, "-"], input=source, text=True, check=True)
            objects.append(path.read_bytes())
        self.assertNotEqual(objects[0], objects[1])
        self.assertEqual(layout(objects[0]), layout(objects[1]))
        self.assertNotEqual(layout(objects[1]), layout(objects[2]))

    def test_group_globals_preserves_compiler_function_sections(self):
        def function(name, alignment):
            return (
                f'.section .text.{name},"ax",@progbits\n'
                f"    .globl {name}\n    .p2align {alignment}\n    .type {name},@function\n"
                f"{name}: # asmr-api: in: none | clobber: none | ret: void\n"
                f"    ret\n    .size {name},.-{name}\n"
            )

        data = '.data\n.globl item\n.type item,@object\nitem:\n.long 0\n'
        original = function("first", 4) + function("second", 3) + data
        self.file.write_text(original)
        result, = self.cli("apply", "--globals", "--only-rule", "globl_list")["files"]
        self.assertEqual(result["rules"], {"globl_list": 1})
        self.assertTrue(result["verified"])
        rewritten = self.file.read_text()
        self.assertIn(".globl first, second\n", rewritten)
        self.assertTrue(rewritten.endswith(data))
        objects = []
        for i, source in enumerate((original, rewritten)):
            obj = self.root / f"compiler-{i}.o"
            subprocess.run(["as", "-o", obj, "-"], input=source, text=True, check=True)
            objects.append(obj.read_bytes())
        self.assertEqual(*objects)

    def test_only_rule_limits_verified_replacements(self):
        unfiltered = self.cli("scan", "--verify", "-I", HEADERS)
        self.assertIn("gas_nop8", unfiltered["files"][0]["rules"])
        selected = self.cli("apply", "--only-rule", "gas_nop5", "--only-rule", "gas_nop8", "-I", HEADERS)
        self.assertTrue(selected["files"][0]["verified"])
        self.assertEqual(selected["files"][0]["rules"], {"gas_nop5": 2, "gas_nop8": 1})
        content = self.file.read_text()
        self.assertIn('    gas_nop5\n', content)
        self.assertIn('    gas_nop8\n', content)
        self.assertIn(".equ DEMO_ONE, 1", content)
        self.assertNotIn("gas_enum", content)

    def test_suggest_imports_reports_missing_macro_in_a_projected_header(self):
        projection = self.root / ".asmr/include/gas-macros/nop.inc"
        projection.parent.mkdir(parents=True)
        projection.write_text('.include "asmr-reuse/gas-macros/gas_nop5.inc"\n')
        known = self.root / ".asmr/include/asmr-reuse/gas-macros/gas_nop5.inc"
        known.parent.mkdir(parents=True)
        known.write_text(".macro gas_nop5\n.byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n.endm\n")
        (self.root / "asmr.toml").write_text('[package]\nname="consumer"\n')
        lock = self.root / "asmr.reuse.lock"
        original_lock = json.dumps({"versions": {"gas-macros": "0.1.9"}, "files": [{
            "kind": "inc", "name": "gas-macros/gas_nop5",
            "sha256": hashlib.sha256(known.read_bytes()).hexdigest(),
        }]})
        lock.write_text(original_lock)
        original = ('.include "gas-macros/nop.inc"\n.text\n'
                    + "    .byte 0x0f, 0x1f, 0x84, 0x00, 0x00, 0x00, 0x00, 0x00\n" * 4)
        self.file.write_text(original)
        self.assertEqual(self.cli("scan", "--only-rule", "gas_nop8", "--installed-only")["files"], [])
        report = self.cli("scan", "--suggest-imports", "--verify", "--diff", "--net-positive",
                          "--only-rule", "gas_nop8")
        candidate, = report["files"]
        self.assertFalse(candidate["verified"])
        self.assertEqual(candidate["rules"], {"gas_nop8": 4})
        self.assertIsNone(report["definition_cost"])
        self.assertIsNone(report["net_saved"])
        self.assertEqual(candidate["required_imports"], ["gas-macros::gas_nop8"])
        self.assertIn('+.include "asmr-reuse/gas-macros/gas_nop8.inc"', candidate["diff"])
        self.assertEqual(report["suggested_imports"], {str(self.root): ["gas-macros::gas_nop8"]})
        self.assertEqual(report["suggested_import_stats"], {str(self.root): {"gas-macros::gas_nop8": {
            "files": 1, "matches": 4, "source_saved": candidate["saved"],
        }}})
        self.assertIn("requires scan", self.cli("apply", "--suggest-imports", succeeds=False))
        self.assertEqual(self.file.read_text(), original)
        self.assertEqual(lock.read_text(), original_lock)

    def test_asff_check_rejects_batch_before_writing(self):
        self.file.unlink()
        (self.root / "asmr.toml").write_text('[package]\nname="demo"\n')
        first, second = (self.root / name for name in ("first.s", "second.s"))
        first.write_text(SOURCE)
        second.write_text(SOURCE)
        checker = self.root / "asff"
        checker.write_text("""#!/bin/sh
test "$1" = check && test "$2" = --no-asm || exit 2
grep -q '^    gas_nop5$' "$3" || exit 3
case "$3" in
    */second.s) printf '%s: ASFF fixture rejected this unit\n' "$3"; exit 1 ;;
esac
""")
        checker.chmod(0o755)
        self.file = self.root
        flags = ("--workspace", "--asff-check", "--only-rule", "gas_nop5", "-I", HEADERS)
        with patch.dict(os.environ, ASMR_ASFF=str(checker)):
            report = self.cli("scan", *flags)
            self.assertEqual([row["verified"] for row in report["files"]], [True, False])
            self.assertIn(str(second), report["verification_errors"][str(second)])
            self.assertIn("ASFF fixture rejected this unit", self.cli("apply", *flags, succeeds=False))
        self.assertEqual(first.read_text(), SOURCE)
        self.assertEqual(second.read_text(), SOURCE)
        with patch.dict(os.environ, ASMR_ASFF=str(checker)):
            report = self.cli("apply", *flags, "--skip-failed")
        self.assertEqual([row["path"] for row in report["files"]], [str(first)])
        self.assertIn(str(second), report["verification_errors"])
        self.assertIn("gas_nop5", first.read_text())
        self.assertEqual(second.read_text(), SOURCE)

    def test_skip_failed_preserves_edits_sharing_another_assembly_unit(self):
        self.file.unlink()
        (self.root / "asmr.toml").write_text('[package]\nname="demo"\n')
        a, b = (self.root / name for name in ("a.inc", "b.inc"))
        snippet = "    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n" * 4
        a.write_text(snippet)
        b.write_text(snippet)
        (self.root / "joined.s").write_text('.text\n.include "a.inc"\n.include "b.inc"\n')
        (self.root / "rejected.s").write_text('.text\n.include "a.inc"\n')
        unrelated = self.root / "independent.s"
        unrelated.write_text(".text\n" + snippet)
        checker = self.root / "asff"
        checker.write_text('#!/bin/sh\ncase "$3" in */rejected.s) exit 1 ;; esac\n')
        checker.chmod(0o755)
        self.file = self.root
        flags = ("--workspace", "--asff-check", "--skip-failed", "--only-rule", "gas_nop5", "-I", HEADERS)
        with patch.dict(os.environ, ASMR_ASFF=str(checker)):
            result = self.cli("apply", *flags)
        self.assertEqual([row["path"] for row in result["files"]], [str(unrelated)])
        self.assertIn("shares an assembly unit", result["verification_errors"][str(b)])
        self.assertEqual(a.read_text(), snippet)
        self.assertEqual(b.read_text(), snippet)

    def test_skip_failed_rechecks_net_savings_after_verification(self):
        self.file.unlink()
        (self.root / "asmr.toml").write_text('[package]\nname="demo"\n')
        snippet = ".text\n" + "    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n" * 10
        first, second = (self.root / name for name in ("first.s", "second.s"))
        first.write_text(snippet)
        second.write_text(snippet)
        checker = self.root / "asff"
        checker.write_text('#!/bin/sh\ncase "$3" in */second.s) exit 1 ;; esac\n')
        checker.chmod(0o755)
        self.file = self.root
        flags = ("--workspace", "--net-positive", "--only-rule", "gas_nop5", "-I", HEADERS)
        initial = self.cli("scan", *flags)
        self.assertGreater(initial["net_saved"], 0)
        self.assertEqual(len(initial["files"]), 2)
        with patch.dict(os.environ, ASMR_ASFF=str(checker)):
            final = self.cli("apply", *flags, "--asff-check", "--skip-failed")
        self.assertEqual(final["files"], [])
        self.assertEqual(final["verified_net_saved"], 0)
        self.assertIn(str(second), final["verification_errors"])
        self.assertEqual(first.read_text(), snippet)
        self.assertEqual(second.read_text(), snippet)

    def test_scan_apply_and_idempotence(self):
        report = self.cli("scan", "--diff")
        self.assertGreater(report["saved"], 0)
        self.assertEqual(report["files"][0]["rules"], {".gas_comdat": 2, "gas_enum": 1, "gas_nop5": 2, "gas_nop8": 1})
        self.assertEqual(self.file.read_text(), SOURCE)
        verified = self.cli("scan", "--verify", "-I", HEADERS)
        self.assertEqual(verified["verified_saved"], report["saved"])
        self.assertEqual(self.file.read_text(), SOURCE)
        applied = self.cli("apply", "-I", HEADERS)
        self.assertEqual(applied["saved"], report["saved"])
        output = self.file.read_text()
        self.assertIn('.equ DEMO_INC, 1\n.include "gas-macros/elf.inc"', output)
        self.assertIn("gas_enum DEMO_, 1, ONE, TWO, THREE, FOUR, FIVE, SIX", output)
        self.assertIn(".globl demo_one\ndemo_one:", output)
        self.assertEqual(self.cli("scan")["files"], [])

    def test_comdat_rodata_after_text(self):
        self.file.write_text(
            '.text\nret\n.section .rodata.example_constant,"aG",@progbits,example_constant,comdat\n'
            'example_constant: .quad 42\n'
        )
        result = self.cli("apply", "-I", HEADERS)
        self.assertEqual(result["files"][0]["rules"], {".gas_rodata_comdat": 1})
        self.assertTrue(result["files"][0]["verified"])
        self.assertIn(".gas_rodata_comdat example_constant", self.file.read_text())

    def test_space_tab_branch_preserves_local_labels_and_fallthrough(self):
        chars = "    cmpl $' ', %eax\n    je 1f\n    cmpl $'\\t', %eax\n    jne 2f\n"
        numbers = "    cmpb $0x20, 1(%rdi)\n    je 1f\n    cmpb $011, 1(%rdi)\n    jne 2f\n"
        distinct_values = numbers.replace("$011, 1(%rdi)", "$011, 2(%rdi)")
        source = ".text\n" + chars + numbers + distinct_values + "    ret\n1:\n    ret\n2:\n    ret\n"
        self.file.write_text(source)
        result = self.cli("apply", "-I", HEADERS)
        self.assertEqual(result["files"][0]["rules"], {"gas_space_tab_branch": 2})
        self.assertTrue(result["files"][0]["verified"])
        output = self.file.read_text()
        self.assertIn("gas_space_tab_branch l, %eax, 1f, 2f", output)
        self.assertIn("gas_space_tab_branch b, 1(%rdi), 1f, 2f", output)
        self.assertIn(distinct_values, output)

        # An older installed combined header takes precedence over the bundled definition.
        installed = self.root / "include/gas-macros/branch.inc"
        installed.parent.mkdir(parents=True)
        installed.write_text(".macro gas_je_space_tab width, value, target\n.endm\n")
        self.file.write_text(source)
        self.assertEqual(self.cli("scan", "--verify", "-I", HEADERS)["files"], [])

    def test_overlapping_constant_batches_preserve_long_runs(self):
        values = [1, 2, 5, 6, 7, 8, 9, 10, 11, 12, 13, 11, 12, 13, 14, 15, 16, 17]
        self.file.write_text("".join(f".equ PREFIX_{chr(65 + i)}, {value}\n" for i, value in enumerate(values)))
        result = self.cli("apply", "-I", HEADERS)
        self.assertEqual(result["files"][0]["rules"], {"gas_equ": 1, "gas_enum": 2})
        self.assertEqual(self.file.read_text(), (
            '.include "gas-macros/equ.inc"\n'
            'gas_equ PREFIX_, "A, 1", "B, 2", "C, 5"\n'
            'gas_enum PREFIX_, 6, D, E, F, G, H, I, J, K\n'
            'gas_enum PREFIX_, 11, L, M, N, O, P, Q, R\n'
        ))

    def test_larger_locked_template_wins_an_overlap(self):
        source = ("    movq %rdi, %rax\n    addq $7, %rax\n"
                  "    addq $8, %rax\n    addq $9, %rax\n")
        candidates = {"demo/a_pair": "".join(source.splitlines(keepends=True)[:2]), "demo/z_full": source}
        files = []
        for export, body in candidates.items():
            header = self.root / ".asmr/include/asmr-reuse" / (export + ".inc")
            header.parent.mkdir(parents=True, exist_ok=True)
            data = f".macro {header.stem}\n{body}.endm\n".encode()
            header.write_bytes(data)
            files.append({"kind": "inc", "name": export, "sha256": hashlib.sha256(data).hexdigest()})
        (self.root / "asmr.reuse.lock").write_text(json.dumps({"files": files}))
        self.file.write_text(".text\n" + source * 5 + "    ret\n")
        report = self.cli("apply", "--locked")
        self.assertEqual(report["files"][0]["rules"], {"z_full": 5})
        self.assertNotIn("a_pair", self.file.read_text())
        self.assertEqual(report["verified_saved"], report["saved"])

    def test_stack_rewrite_keeps_register_order_and_labels(self):
        self.file.write_text("""
.text
.globl demo
demo:
    pushq %rbx
    pushq %r12
    pushq %r13
    pushq %r14
    popq %r14
    popq %r13
    popq %r12
    popq %rbx
    ret
""")
        self.assertEqual(self.cli("scan")["files"], [])
        report = self.cli("apply", "--stack", "-I", HEADERS)
        self.assertEqual(report["files"][0]["rules"], {"gas_push": 1, "gas_pop": 1})
        self.assertGreater(report["verified_saved"], 0)
        self.assertIn("gas_push rbx, r12, r13, r14", self.file.read_text())
        self.assertIn("gas_pop r14, r13, r12, rbx", self.file.read_text())
        self.assertEqual(self.cli("scan", "--stack")["files"], [])

    def test_set_include_guard(self):
        self.file.write_text(SOURCE.replace(".equ DEMO_INC, 1", ".set DEMO_INC, 1"))
        result = self.cli("apply", "-I", HEADERS)
        self.assertGreater(result["verified_saved"], 0)
        self.assertIn('.set DEMO_INC, 1\n.include "gas-macros/elf.inc"', self.file.read_text())

    def test_header_verification_uses_its_assembly_units(self):
        guard = ".equ DEMO_INC, 1\n"
        self.file.write_text(SOURCE.replace(guard, guard + ".if ROOT_ONLY != 7\n.error \"wrong unit\"\n.endif\n"))
        units = [self.root / name for name in ("first.s", "second.s")]
        for unit in units:
            unit.write_text('.equ ROOT_ONLY, 7\n.include "demo.inc" # use the shared header\n')
        standalone = self.cli("scan", "--verify", "-I", HEADERS)
        self.assertEqual(standalone["verified_saved"], 0)
        self.assertEqual(standalone["verified_definition_cost"], 0)
        self.assertEqual(standalone["verified_net_saved"], 0)
        verified = self.cli("apply", "-I", HEADERS, "--unit", units[0], "--unit", units[1])
        self.assertGreater(verified["verified_saved"], 0)
        self.assertIn("gas_nop5", self.file.read_text())

    def test_workspace_verifies_headers_in_direct_and_nested_callers(self):
        header = self.file
        guard = ".equ DEMO_INC, 1\n"
        original = SOURCE.replace(guard, guard + ".if ROOT_ONLY != 7\n.error \"wrong unit\"\n.endif\n"
                                                 '.include "wrapper.inc"\n')
        header.write_text(original)
        (self.root / "asmr.toml").write_text('[package]\nname="demo"\n')
        units = [self.root / name for name in ("first.s", "second.s")]
        (self.root / "wrapper.inc").write_text('.ifndef WRAPPER_INC\n.equ WRAPPER_INC, 1\n'
                                                '.include "demo.inc"\n.endif\n')
        units[0].write_text('.equ ROOT_ONLY, 7\n.include "demo.inc"\n')
        source = '.equ ROOT_ONLY, 7\n.include "wrapper.inc"\n'
        units[1].write_text(source)
        self.file = self.root

        flags = ("--workspace", "--verify", "-I", HEADERS)
        report = self.cli("scan", *flags)
        (candidate,) = report["files"]
        self.assertTrue(candidate["verified"])
        self.assertEqual(candidate["units"], [str(unit) for unit in units])
        self.assertFalse(report["verification_errors"])
        self.file = header
        selected = self.cli("scan", "--callers", "-I", HEADERS)
        self.assertEqual(selected["files"], report["files"])
        self.file = self.root
        units[1].write_text(source.replace("ROOT_ONLY, 7", "ROOT_ONLY, 8"))
        report = self.cli("scan", *flags)
        self.assertFalse(report["files"][0]["verified"])
        self.assertIn(str(units[1]), report["verification_errors"][str(header)])
        self.assertIn("wrong unit", report["verification_errors"][str(header)])
        self.file = header
        refused = self.cli("apply", "--callers", "-I", HEADERS, succeeds=False)
        self.assertIn(str(units[1]), refused)
        self.assertEqual(header.read_text(), original)
        units[1].write_text(source)
        applied = self.cli("apply", "--callers", "-I", HEADERS)
        self.assertTrue(applied["files"][0]["verified"])
        self.assertIn("gas_nop5", header.read_text())
        self.assertEqual(units[1].read_text(), source)

    def test_shared_caller_must_preserve_elf_with_all_edits(self):
        header = self.file
        header_source = "    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n" * 4
        header.write_text(header_source)
        unit = self.root / "main.s"
        unit_source = """.include "demo.inc"
.section .text.first_function,"axG",@progbits,first_function,comdat
first_function:
    ret
.section .text.second_function,"axG",@progbits,second_function,comdat
second_function:
    ret
.ifdef GAS_MACROS_NOP_INC
.ifdef GAS_MACROS_ELF_INC
    .byte 42
.endif
.endif
"""
        unit.write_text(unit_source)
        flags = ("--callers", "-I", HEADERS)
        for path in (header, unit):
            self.file = path
            (candidate,) = self.cli("scan", *flags)["files"]
            self.assertTrue(candidate["verified"])
        self.file = self.root
        report = self.cli("scan", *flags)
        self.assertEqual(len(report["files"]), 2)
        self.assertEqual(report["verified_saved"], 0)
        self.assertEqual(report["verified_definition_cost"], 0)
        for path in (header, unit):
            self.assertIn("ELF comparison failed", report["verification_errors"][str(path)])
        self.assertIn("ELF comparison failed", self.cli("apply", *flags, succeeds=False))
        self.assertEqual(header.read_text(), header_source)
        self.assertEqual(unit.read_text(), unit_source)
        unit.write_text(unit_source.replace(".byte 42", "# no emitted byte"))
        applied = self.cli("apply", *flags)
        self.assertEqual(len(applied["files"]), 2)
        self.assertTrue(all(candidate["verified"] for candidate in applied["files"]))

    def test_verified_net_cost_counts_shared_header_once(self):
        single = self.cli("scan", "--verify", "-I", HEADERS)
        another = self.root / "another.inc"
        another.write_text(SOURCE)
        both = json.loads(subprocess.check_output(
            [CLI, "scan", self.file, another, "--verify", "-I", HEADERS, "--json"],
            cwd=self.root, text=True,
        ))
        cost = single["verified_definition_cost"]
        self.assertGreater(cost, 0)
        self.assertEqual(both["verified_saved"], 2 * single["verified_saved"])
        self.assertEqual(both["verified_definition_cost"], cost)
        self.assertEqual(both["verified_net_saved"], both["verified_saved"] - cost)
        self.assertEqual(both["net_saved"], both["verified_net_saved"])

    def test_header_verification_rejects_inactive_include(self):
        unit = self.root / "inactive.s"
        unit.write_text('.if 0\n.include "demo.inc"\n.endif\n')
        error = self.cli("apply", "-I", HEADERS, "--unit", unit, succeeds=False)
        self.assertIn("GAS did not read", error)
        self.assertEqual(self.file.read_text(), SOURCE)

    def test_net_positive_amortizes_definitions_across_files(self):
        nop = "    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n"
        cost = (HEADERS / "gas-macros/nop.inc").stat().st_size
        include = len('.include "gas-macros/nop.inc"\n')
        repeats = (cost * 3 // 4 + include) // (len(nop) - len("    gas_nop5\n"))
        source = ".text\n" + nop * repeats + "    ret\n"
        self.file.write_text(source)
        self.assertLess(self.cli("scan", "--verify", "-I", HEADERS)["verified_net_saved"], 0)
        flags = ("--net-positive", "-I", HEADERS)
        self.assertEqual(self.cli("apply", *flags)["files"], [])
        self.assertEqual(self.file.read_text(), source)

        other = self.root / "another.inc"
        other.write_text(source)
        report = self.cli("apply", other, *flags)
        self.assertEqual(len(report["files"]), 2)
        self.assertGreater(report["verified_net_saved"], 0)
        self.assertEqual(report["verified_definition_cost"], cost)
        for path in (self.file, other):
            self.assertEqual(path.read_text().count("gas_nop5"), repeats)

    def test_net_positive_accounts_for_an_existing_context_include(self):
        source = ".text\n" + "    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n" * 2 + "    ret\n"
        self.file.write_text(source)
        context = self.root / "context.inc"
        include = '.include "gas-macros/nop.inc"\n'
        flags = ("--net-positive", "-I", HEADERS, "--only-rule", "gas_nop5")
        context.write_text(".if 0\n" + include + ".endif\n")
        self.assertEqual(self.cli("apply", context, *flags)["files"], [])
        context.write_text(include)
        report = self.cli("apply", context, *flags)
        rewritten, = report["files"]
        self.assertTrue(rewritten["verified"])
        self.assertEqual(rewritten["rules"], {"gas_nop5": 2})
        self.assertEqual(report["verified_definition_cost"], 0)
        self.assertEqual(report["verified_net_saved"], report["verified_saved"])
        self.assertEqual(context.read_text(), include)

    def test_net_positive_can_keep_native_edits_in_a_filtered_file(self):
        source = (".text\n    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n"
                  '.include "gas-macros/nop.inc"\n'
                  ".section .rodata\n"
                  + "".join(f'op_{name}: .asciz "{name}"\n'
                            for name in ("movq", "movl", "cmpq", "cmpl", "testq")))
        self.file.write_text(source)
        report = self.cli("apply", "--net-positive", "--strings", "-I", HEADERS)
        self.assertEqual(report["files"][0]["rules"], {"irp_asciz": 1})
        self.assertIn("    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n", self.file.read_text())
        self.assertGreater(report["verified_net_saved"], 0)

    def test_compact_includes_needs_an_exact_set_of_verified_sparse_files(self):
        includes = self.root / ".asmr/include"
        files = []
        for name, data in {"gas_nop5": "0x0f, 0x1f, 0x44, 0x00, 0x00",
                           "gas_nop8": "0x0f, 0x1f, 0x84, 0x00, 0x00, 0x00, 0x00, 0x00"}.items():
            guard = "ASMR_REUSE_" + hashlib.sha256(f"gas-macros::{name}".encode()).hexdigest()[:24]
            source = f".ifndef {guard}\n.equ {guard}, 1\n.macro {name}\n    .byte {data}\n.endm\n.endif\n"
            header = includes / f"asmr-reuse/gas-macros/{name}.inc"
            header.parent.mkdir(parents=True, exist_ok=True)
            header.write_text(source)
            files.append({"kind": "inc", "name": f"gas-macros/{name}",
                          "sha256": hashlib.sha256(source.encode()).hexdigest()})
        (self.root / "asmr.reuse.lock").write_text(json.dumps({"files": files, "versions": {"gas-macros": "1"}}))
        projection = includes / "gas-macros/nop.inc"
        projection.parent.mkdir()
        direct = "".join(f'.include "asmr-reuse/{entry["name"]}.inc"\n' for entry in files)
        projection.write_text(direct)
        flags = ("--compact-includes", "--net-positive")

        original = "".join(reversed(direct.splitlines(keepends=True))) + ".text\n    gas_nop5\n    gas_nop8\n    ret\n"
        self.file.write_text(original)
        report = self.cli("apply", *flags, "--only-rule", "projected_include_list")
        self.assertEqual(report["files"][0]["rules"], {"projected_include_list": 1})
        self.assertEqual(report["verified_definition_cost"], 0)
        self.assertEqual(self.file.read_text().count(".include "), 1)
        self.assertIn('.include "gas-macros/nop.inc"', self.file.read_text())

        self.file.write_text(".text\n" + (
            "    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n"
            "    .byte 0x0f, 0x1f, 0x84, 0x00, 0x00, 0x00, 0x00, 0x00\n"
        ) * 8 + "    ret\n")
        report = self.cli("apply", "--compact-includes")
        copied, = report["files"]
        self.assertEqual(copied["rules"], {"gas_nop5": 8, "gas_nop8": 8})
        self.assertEqual(copied["used_sparse_exports"], ["gas-macros::gas_nop5", "gas-macros::gas_nop8"])
        self.assertEqual(self.file.read_text().count(".include "), 1)
        self.assertIn('.include "gas-macros/nop.inc"', self.file.read_text())

        self.file.write_text(original.replace("gas_nop8.inc\"\n", 'gas_nop8.inc" # keep this note\n'))
        self.assertEqual(self.cli("apply", *flags)["files"], [])
        self.file.write_text(original)
        projection.write_text(direct + '.include "asmr-reuse/gas-macros/gas_nop16.inc"\n')
        self.assertEqual(self.cli("apply", *flags)["files"], [])
        projection.write_text(direct)
        (includes / "asmr-reuse/gas-macros/gas_nop8.inc").write_text(".macro gas_nop8\n.endm\n")
        self.assertEqual(self.cli("apply", *flags)["files"], [])

    def test_whitespace_rewrites_preserve_order_and_local_labels(self):
        self.file.write_text(r"""
.include "gas-macros/branch.inc"
.text
    cmpb $' ', %al
    jz 1f
    cmpb $'\t', %al
    je 1f
    gas_je_any l, %eax, .Ldone, $' ', $'\t', $'\n', $'\r'
    gas_je_any l, %eax, .Ldone, $' ', $'\t', $'\r', $'\n'
1:
.Ldone:
    ret
""".lstrip())
        report = self.cli("apply", "-I", HEADERS)
        self.assertEqual(report["files"][0]["rules"], {"gas_je_space_tab": 1, "gas_je_json_space": 1})
        source = self.file.read_text()
        self.assertIn("gas_je_space_tab b, %al, 1f", source)
        self.assertIn("gas_je_json_space l, %eax, .Ldone", source)
        self.assertIn(r"gas_je_any l, %eax, .Ldone, $' ', $'\t', $'\r', $'\n'", source)
        self.assertEqual(self.cli("scan")["files"], [])

    def test_text_templates_preserve_quoted_bytes_and_length(self):
        self.file.write_text(r"""
.section .rodata
msg:
    .ascii "a,b\n\"quoted\""
.equ msg_len, . - msg
other: .asciz "with NUL"
.equ other_len,.-other
""".lstrip())
        result = self.cli("apply", "-I", HEADERS)
        self.assertEqual(result["files"][0]["rules"], {"gas_ascii_len": 1, "gas_asciz_len": 1})
        self.assertIn(r'gas_ascii_len msg, "a,b\n\"quoted\""', self.file.read_text())
        self.assertEqual(self.cli("scan")["files"], [])

    def test_comparisons_keep_width_order_and_local_labels(self):
        self.file.write_text(r"""
.text
    cmpb $' ', %al
    je 1f
    cmpb $'#', %al
    je 1f
    cmpb $'\t', %al
    je 1f
    cmpl $0x21, %eax
    je 1f
    cmpl $-1, %eax
    je 1f
    cmpq $2, %rax
    je 2f
    cmpq $3, %rax
    je 1f
1:
    ret
2:
    ret
""".lstrip())
        result = self.cli("apply", "-I", HEADERS)
        self.assertEqual(result["files"][0]["rules"], {"gas_je_any": 2})
        output = self.file.read_text()
        self.assertIn(r"gas_je_any b, %al, 1f, $' ', $'#', $'\t'", output)
        self.assertIn("gas_je_any l, %eax, 1f, $0x21, $-1", output)
        self.assertIn("cmpq $2, %rax\n    je 2f\n    cmpq $3, %rax", output)
        self.assertEqual(self.cli("scan")["files"], [])

    def test_branch_cases_preserve_order_targets_and_fallthrough(self):
        self.file.write_text(r"""
.include "gas-macros/branch-cases.inc"
.text
    cmpb $'x', %al
    jz 1f
    cmpb $'y', %al
    je 3f
    cmpb $'x', %al
    je 2f
    movq $9, %rax
1:
    ret
2:
    ret
3:
    ret
""".lstrip())
        self.assertEqual(self.cli("scan")["files"], [])
        report = self.cli("apply", "--cases", "-I", HEADERS)
        self.assertEqual(report["files"][0]["rules"], {"gas_je_cases": 1})
        self.assertTrue(report["files"][0]["verified"])
        self.assertIn("gas_je_cases b, %al, $'x', 1f, $'y', 3f, $'x', 2f\n    movq $9, %rax",
                      self.file.read_text())

    def test_branch_case_pair_uses_the_existing_macro_for_distinct_targets(self):
        self.file.write_text(
            '.include "gas-macros/branch-cases.inc"\n.text\n'
            "    cmpq $4, %rax\n    je 1f\n    cmpq $5, %rax\n    je 2f\n"
            "1:\n    ret\n2:\n    ret\n"
        )
        result, = self.cli("apply", "--cases", "-I", HEADERS, "--net-positive")["files"]
        self.assertEqual(result["rules"], {"gas_je_cases": 1})
        self.assertTrue(result["verified"])
        self.assertIn("    gas_je_cases q, %rax, $4, 1f, $5, 2f\n1:\n", self.file.read_text())

    def test_compare_inequality_preserves_operand_width_and_condition(self):
        self.file.write_text(
            '.include "gas-macros/compare-branch.inc"\n.text\n'
            "    cmpq $4, %rax\n    jnz .Lmismatch\n"
            "    cmpb $5, (%rdi,%rsi,2)\n    jne .Lmismatch\n"
            "    cmpq $6, %rax\n    je .Lsame\n"
            ".Lsame:\n    ret\n.Lmismatch:\n    ret\n"
        )
        result, = self.cli("apply", "-I", HEADERS, "--only-rule", "gas_raxne")["files"]
        self.assertEqual(result["rules"], {"gas_raxne": 1})
        self.assertTrue(result["verified"])
        rewritten = self.file.read_text()
        self.assertIn("gas_raxne 4, .Lmismatch", rewritten)
        self.assertIn("    cmpb $5, (%rdi,%rsi,2)\n    jne .Lmismatch\n", rewritten)
        self.assertIn("    cmpq $6, %rax\n    je .Lsame\n", rewritten)

    def test_test_branch_preserves_width_operands_and_jump_encoding(self):
        untouched = "    testq %rdi, %rsi\n    jz 1f\n    testq %rdi, %rdi\n    jg 1f\n"
        self.file.write_text(".text\n" + untouched + (
            "    testb %dil, %dil\n    je    1f\n"
            "    testl %ecx, %ecx\n    jne   1f\n"
            "    testq %rax, %rax\n    js    1f\n"
            "    testw %ax, %ax\n    jl    1f\n"
            "    testq %rbx, %rbx\n    jle   1f\n"
        ) * 12 + "1:\n    ret\n")
        report = self.cli("apply", "-I", HEADERS)
        self.assertEqual(report["files"][0]["rules"], {f"gas_test_{j}": 12 for j in ("jnz", "js", "jz", "jl", "jle")})
        self.assertTrue(report["files"][0]["verified"])
        source = self.file.read_text()
        self.assertIn(untouched, source)
        self.assertIn("    gas_test_jz b, %dil, 1f\n"
                      "    gas_test_jnz l, %ecx, 1f\n"
                      "    gas_test_js q, %rax, 1f\n"
                      "    gas_test_jl w, %ax, 1f\n"
                      "    gas_test_jle q, %rbx, 1f\n", source)

    def test_loop_limit_preserves_operand_order_and_unsigned_branch(self):
        untouched = "    incq %rcx\n    cmpq %rcx, %rax\n    jae 1f\n"
        self.file.write_text(
            ".text\n" + untouched
            + ("    incq %rcx\n    cmpq 8(%rdi,%rsi,2), %rcx\n    jnb 1f\n" * 8)
            + "1:\n    ret\n"
        )
        report = self.cli("apply", "--only-rule", "gas_inc_jae", "-I", HEADERS)
        result, = report["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"gas_inc_jae": 8})
        source = self.file.read_text()
        self.assertIn(untouched, source)
        self.assertIn('.include "gas-macros/loop.inc"\n', source)
        self.assertEqual(source.count('gas_inc_jae %rcx, "8(%rdi,%rsi,2)", 1f'), 8)

    def test_displacement_template_recovers_a_shared_base(self):
        self.file.write_text(
            ".macro write_pair offset\n"
            "    movb %al, (\\offset+0)(%rdi,%rcx,2)\n"
            "    movb %dl, (\\offset+1)(%rdi,%rcx,2)\n"
            ".endm\n.text\n"
            "    movb %al, (%rdi,%rcx,2)\n    movb %dl, 1(%rdi,%rcx,2)\n"
            "    movb %al, -3(%rdi,%rcx,2)\n    movb %dl, -2(%rdi,%rcx,2)\n"
            "    movb %al, 8(%rdi,%rcx,2)\n    movb %dl, 10(%rdi,%rcx,2)\n"
            "    movb %al, 16(%rdi,%rcx,2)\n    movb %dl, 17(%rdi,%rsi,2)\n"
            "    ret\n"
        )
        result, = self.cli("apply", "--local", "--only-rule", "write_pair")["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"write_pair": 2})
        self.assertIn("    write_pair 0\n    write_pair -3\n"
                      "    movb %al, 8(%rdi,%rcx,2)\n    movb %dl, 10(%rdi,%rcx,2)\n"
                      "    movb %al, 16(%rdi,%rcx,2)\n    movb %dl, 17(%rdi,%rsi,2)\n",
                      self.file.read_text())

    def test_increment_pair_preserves_order_and_jump_direction(self):
        body = ("1:\n    incq %rcx\n    incq %rdx\n    jmp 1b\n"
                "    incq %rsi\n    incq %rsi\n    jmp .Ldone\n"
                "    incq %rsi\n    incq %rdx\n    jne .Ldone\n.Ldone:\n    ret\n")
        self.file.write_text('.include "gas-macros/loop.inc"\n.text\n' + body)
        result, = self.cli("apply", "-I", HEADERS, "--only-rule", "gas_next2")["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"gas_next2": 2})
        self.assertIn("    gas_next2 %rcx, %rdx, 1b\n"
                      "    gas_next2 %rsi, %rsi, .Ldone\n"
                      "    incq %rsi\n    incq %rdx\n    jne .Ldone\n", self.file.read_text())

    def test_byte_templates_keep_range_targets_and_the_cursor_operand(self):
        untouched = "    cmpb $9, (%rdi)\n    jne 1f\n    incq %rsi\n"
        different_targets = "    cmpb $1, %al\n    jb 1f\n    cmpb $3, %al\n    ja 2f\n"
        self.file.write_text(
            '.include "gas-macros/loop.inc"\n.include "gas-macros/compare-branch.inc"\n.text\n'
            + untouched + different_targets
            + "    cmpb $'x', (%rdi)\n    jnz 1f\n    incq %rdi\n"
            + "    cmpb $'y', (%rsi)\n    jne 1f\n    incq %rsi\n"
            + "    cmpb $'0', %al\n    jc 1f\n    cmpb $'9', %al\n    ja 1f\n"
            + "    cmpb $'A', %dl\n    jb 1f\n    cmpb $'Z', %dl\n    ja 1f\n"
            + "1:\n    ret\n2:\n    ret\n"
        )
        report = self.cli("apply", "-I", HEADERS, "--only-rule", "gas_byte_outside",
                          "--only-rule", "gas_consume_byte")
        result, = report["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"gas_byte_outside": 2, "gas_consume_byte": 2})
        rewritten = self.file.read_text()
        self.assertIn(untouched, rewritten)
        self.assertIn(different_targets, rewritten)
        self.assertIn("gas_consume_byte 'x', 1f\n", rewritten)
        self.assertIn("gas_consume_byte 'y', 1f, %rsi\n", rewritten)
        self.assertIn("gas_byte_outside '0', '9', 1f\n", rewritten)
        self.assertIn("gas_byte_outside 'A', 'Z', 1f, %dl\n", rewritten)

    def test_branch_templates_keep_memory_operands_and_order(self):
        self.file.write_text(r"""
.include "gas-macros/branch.inc"
.include "gas-macros/branch-cases.inc"
.text
    cmpb $' ', 1(%rdi,%rsi,2)
    je 1f
    cmpb $'\t', 1(%rdi,%rsi,2)
    je 1f
    cmpb $'x', (%rdi,%rsi)
    jz 1f
    cmpb $'z', (%rdi,%rsi)
    je 2f
    cmpb $'x', (%rdi,%rsi)
    je 3f
1:
    ret
2:
    ret
3:
    ret
""".lstrip())
        report = self.cli("apply", "--cases", "--net-positive", "-I", HEADERS)
        self.assertEqual(report["files"][0]["rules"], {"gas_je_any": 1, "gas_je_cases": 1})
        self.assertTrue(report["files"][0]["verified"])
        self.assertEqual(report["verified_definition_cost"], 0)
        output = self.file.read_text()
        self.assertIn(r"""gas_je_any b, "1(%rdi,%rsi,2)", 1f, $' ', $'\t'""", output)
        self.assertIn("""gas_je_cases b, "(%rdi,%rsi)", $'x', 1f, $'z', 2f, $'x', 3f""", output)

    def test_wrong_macro_preserves_source(self):
        headers = self.root / "include" / "gas-macros"
        headers.mkdir(parents=True)
        (headers / "nop.inc").write_text(
            (HEADERS / "gas-macros/nop.inc").read_text().replace("0x44", "0x45"))
        error = self.cli("apply", "-I", HEADERS, succeeds=False)
        self.assertIn("ELF comparison failed", error)
        self.assertEqual(self.file.read_text(), SOURCE)

    def test_locked_macro_matches_its_exported_constant_default(self):
        export = "std::std_write"
        guard = "ASMR_REUSE_" + hashlib.sha256(export.encode()).hexdigest()[:24]
        header = self.root / ".asmr/include/asmr-reuse/std/std_write.inc"
        header.parent.mkdir(parents=True)
        definition = (
            f".ifndef {guard}\n.equ {guard}, 1\n"
            ".ifndef LINUX_WRITE\n.equ LINUX_WRITE, 1\n.endif\n"
            ".macro std_write fd, buf, len\n"
            "    movq $LINUX_WRITE, %rax\n    movq \\fd, %rdi\n"
            "    leaq \\buf(%rip), %rsi\n    movq \\len, %rdx\n    syscall\n"
            ".endm\n.endif\n"
        )
        header.write_text(definition)
        (self.root / "asmr.reuse.lock").write_text(json.dumps({"files": [{
            "kind": "inc", "name": "std/std_write", "sha256": hashlib.sha256(definition.encode()).hexdigest(),
        }]}))
        prefix = '.section .rodata\nmessage: .ascii "test"\n.text\n.equ WRITE_NR, 1\n'
        block = (
            "    movq ${number}, %rax\n    movq $2, %rdi\n"
            "    leaq message(%rip), %rsi\n    movq $4, %rdx\n    syscall\n"
        )
        literal = block.format(number=1)
        alias = block.format(number="WRITE_NR")
        unrelated = block.format(number=2)
        self.file.write_text(prefix + literal + alias + unrelated)
        report = self.cli("apply", "--locked")
        self.assertEqual(report["files"][0]["rules"], {"std_write": 2})
        self.assertTrue(report["files"][0]["verified"])
        self.assertEqual(report["files"][0]["used_sparse_exports"], [export])
        self.assertEqual(report["used_sparse_exports"], {str(self.root): [export]})
        self.assertIn("    std_write $2, message, $4\n" * 2 + unrelated, self.file.read_text())

        overridden = prefix + ".equ LINUX_WRITE, 2\n" + literal * 2
        self.file.write_text(overridden)
        error = self.cli("apply", "--macro", export, succeeds=False)
        self.assertIn("ELF comparison failed", error)
        self.assertEqual(self.file.read_text(), overridden)

        self.file.write_text(prefix + ".equ LINUX_WRITE, 2\n"
                             + '.include "asmr-reuse/std/std_write.inc"\n'
                             + block.format(number="LINUX_WRITE") * 2)
        report = self.cli("apply", "--macro", export)
        self.assertEqual(report["files"][0]["rules"], {"std_write": 2})
        self.assertTrue(report["files"][0]["verified"])
        self.assertEqual(report["files"][0]["used_sparse_exports"], [export])
        self.assertEqual(self.file.read_text().count('.include "asmr-reuse/std/std_write.inc"'), 1)

        public = prefix + ".globl LINUX_WRITE\n" + literal * 2
        self.file.write_text(public)
        error = self.cli("apply", "--macro", export, succeeds=False)
        self.assertIn("ELF comparison failed", error)
        self.assertEqual(self.file.read_text(), public)

    def test_sparse_rewrite_verifies_locked_transitive_headers(self):
        headers = self.root / ".asmr/include/asmr-reuse/gas-macros"
        headers.mkdir(parents=True)
        exports = {
            "gas_je_any": ".macro gas_je_any width, value, target, immediates:vararg\n"
            ".irp imm, \\immediates\n    cmp\\width \\imm, \\value\n    je \\target\n.endr\n.endm\n",
            "gas_je_space_tab": '.include "asmr-reuse/gas-macros/gas_je_any.inc"\n'
            ".macro gas_je_space_tab width, value, target\n"
            "    gas_je_any \\width, \\value, \\target, $' ', $'\\t'\n.endm\n",
        }
        files = []
        for name, definition in exports.items():
            digest = hashlib.sha256(f"gas-macros::{name}".encode()).hexdigest()[:24]
            guard = f"ASMR_REUSE_{digest}"
            data = f".ifndef {guard}\n.equ {guard}, 1\n{definition}.endif\n".encode()
            (headers / f"{name}.inc").write_bytes(data)
            files.append({"kind": "inc", "name": f"gas-macros/{name}", "sha256": hashlib.sha256(data).hexdigest()})
        (self.root / "asmr.reuse.lock").write_text(json.dumps({
            "versions": {"gas-macros": "0.1.9"}, "files": files,
        }))
        branch = "    cmpb $' ', %al\n    je 1f\n    cmpb $'\\t', %al\n    je 1f\n    nop\n"
        padding = "    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n"
        original = ".text\n" + branch * 6 + padding * 4 + "1:\n    ret\n"
        self.file.write_text(original)
        result = self.cli("apply", "-I", HEADERS)
        self.assertEqual(result["files"][0]["rules"], {"gas_je_space_tab": 6})
        output = self.file.read_text()
        self.assertIn('.include "asmr-reuse/gas-macros/gas_je_space_tab.inc"', output)
        self.assertIn(padding, output)

        wrapper = 'asmr-reuse/gas-macros/gas_je_space_tab.inc'
        provider = 'asmr-reuse/gas-macros/gas_je_any.inc'
        wrapper_cost = (headers / 'gas_je_space_tab.inc').stat().st_size
        per_branch = len(branch) - len('    gas_je_space_tab b, %al, 1f\n    nop\n')
        repeats = (wrapper_cost + len(f'.include "{wrapper}"\n')) // per_branch + 1
        self.file.write_text('.text\n' + branch * repeats + '1:\n    ret\n')
        flags = ('--net-positive', '--only-rule', 'gas_je_space_tab', '-I', HEADERS)
        self.assertEqual(self.cli('scan', *flags)['files'], [])
        context = self.root / 'context.inc'
        context.write_text(f'.include "{provider}"\n')
        report = self.cli('apply', context, *flags)
        self.assertEqual(report['files'][0]['rules'], {'gas_je_space_tab': repeats})
        self.assertEqual(report['verified_definition_cost'], wrapper_cost)
        self.assertGreater(report['verified_net_saved'], 0)

        self.file.write_text(original)
        (headers / "gas_je_any.inc").write_text(".error \"must not reach the assembler\"\n")
        error = self.cli("apply", "-I", HEADERS, succeeds=False)
        self.assertIn("macro does not match asmr.reuse.lock", error)
        self.assertEqual(self.file.read_text(), original)

    def test_projected_header_only_provides_its_selected_exports(self):
        include = self.root / ".asmr/include"
        (include / "gas-macros").mkdir(parents=True)
        sparse = include / "asmr-reuse/gas-macros"
        sparse.mkdir(parents=True)
        (include / "gas-macros/equ.inc").write_text('.include "asmr-reuse/gas-macros/gas_equ.inc"\n')
        definitions = (HEADERS / "gas-macros/equ.inc").read_text()
        files = []

        def lock_export(name):
            start = definitions.index(f".macro {name} ")
            end = definitions.index(".endm\n", start) + len(".endm\n")
            data = definitions[start:end].encode()
            (sparse / f"{name}.inc").write_bytes(data)
            files.append({"kind": "inc", "name": f"gas-macros/{name}", "sha256": hashlib.sha256(data).hexdigest()})
            (self.root / "asmr.reuse.lock").write_text(json.dumps({
                "versions": {"gas-macros": "0.1.9"}, "files": files,
            }))

        lock_export("gas_equ")
        original = '.include "gas-macros/equ.inc"\n' + "".join(
            f".equ {prefix}_{name}, {value}\n"
            for prefix, first in (("DEMO", 1), ("OTHER", 10), ("NEXT", 20), ("LAST", 30))
            for value, name in enumerate(("ONE", "TWO", "THREE", "FOUR"), first)
        )
        self.file.write_text(original)
        report = self.cli("scan", "--verify", "--diff")
        self.assertEqual(report["files"][0]["rules"], {"gas_equ": 4})
        self.assertTrue(report["files"][0]["verified"])
        self.assertNotIn('+.include "asmr-reuse/gas-macros/gas_equ.inc"', report["files"][0]["diff"])

        lock_export("gas_enum")
        report = self.cli("apply")
        self.assertEqual(report["files"][0]["rules"], {"gas_enum": 4})
        self.assertIn('.include "asmr-reuse/gas-macros/gas_enum.inc"', self.file.read_text())

    def test_clear_qwords_preserves_store_order_and_addresses(self):
        untouched = "    movq $1, (%rdi)\n    movq $0, (%rdi,%rcx,8)\n    movq $0, %rax\n"
        stores = "    movq $0, counter(%rip)\n    movq $0, -8(%rsp)\n    movq $0, (%rdi)\n"
        self.file.write_text(".text\n" + untouched + stores * 3 + "    ret\n")
        self.assertEqual(self.cli("scan")["files"], [])
        report = self.cli("apply", "--clear", "-I", HEADERS)
        self.assertEqual(report["files"][0]["rules"], {"gas_clear_qwords": 1})
        output = self.file.read_text()
        self.assertIn(untouched, output)
        self.assertIn("gas_clear_qwords " + ", ".join(["counter(%rip), -8(%rsp), (%rdi)"] * 3), output)
        self.assertEqual(self.cli("scan", "--clear")["files"], [])

    def test_locked_clear_qwords_uses_only_the_dedicated_rule(self):
        name = "gas-macros/gas_clear_qwords"
        header = self.root / ".asmr/include/asmr-reuse" / (name + ".inc")
        header.parent.mkdir(parents=True)
        guard = b"ASMR_REUSE_" + hashlib.sha256(b"gas-macros::gas_clear_qwords").hexdigest()[:24].encode()
        definition = (HEADERS / "gas-macros/clear.inc").read_bytes().replace(b"GAS_MACROS_CLEAR_INC", guard)
        header.write_bytes(definition)
        (self.root / "asmr.reuse.lock").write_text(json.dumps({"versions": {"gas-macros": "0.1.10"}, "files": [
            {"kind": "inc", "name": name, "sha256": hashlib.sha256(definition).hexdigest()},
        ]}))
        register_moves = ".equ O_RDONLY, 0\n" + "    movq $O_RDONLY, %rsi\n" * 6
        stores = "".join(f"    movq $0, {offset}(%rdi)\n" for offset in range(0, 64, 8))
        self.file.write_text(".text\n" + register_moves + stores + "    ret\n")
        self.assertEqual(self.cli("scan", "--locked", "--verify")["files"], [])
        report = self.cli("apply", "--locked", "--clear")
        candidate, = report["files"]
        self.assertEqual(candidate["rules"], {"gas_clear_qwords": 1})
        self.assertTrue(candidate["verified"])
        text = self.file.read_text()
        self.assertIn(register_moves, text)
        self.assertIn("gas_clear_qwords 0(%rdi), 8(%rdi)", text)

    def test_string_tables_preserve_labels_without_importing_headers(self):
        names = ("movq", "movl", "cmpq", "cmpl", "testq")
        regs = ("rax", "rbx", "rcx", "rdx", "r8")
        directives = ("byte", "word", "int", "long", "quad")
        separator = 'arbitrary: .asciz "a string with whitespace"\n'
        source = (".section .rodata\n"
                  + "".join(f'op_{name}: .asciz "{name}"\n' for name in names)
                  + separator
                  + "".join(f'reg_{reg}: .asciz "%{reg}"\n' for reg in regs)
                  + "".join(f'dir_{name}: .asciz ".{name}"\n' for name in directives))
        self.file.write_text(source)
        self.assertEqual(self.cli("scan")["files"], [])
        report = self.cli("apply", "--strings")
        self.assertEqual(report["files"][0]["rules"], {"irp_asciz": 3})
        self.assertGreater(report["verified_net_saved"], 0)
        self.assertEqual(report["definition_cost"], 0)
        output = self.file.read_text()
        self.assertIn('op_\\name: .asciz "\\name"', output)
        self.assertIn('reg_\\name: .asciz "%\\name"', output)
        self.assertIn('dir_\\name: .asciz ".\\name"', output)
        self.assertIn(separator, output)
        self.assertNotIn(".include", output)
        self.assertEqual(self.cli("scan", "--strings")["files"], [])

    def test_quad_tables_preserve_relocations_widths_and_sentinels(self):
        def rows(prefix, width=""):
            entries = [f"{prefix}_{i}{width}" for i in range(10)]
            return ("    .quad " + ", ".join(entries[:5]) + "\n"
                    + "    .quad " + ", ".join(entries[5:]) + (", 0, 0\n" if width else ", 0\n"))

        mixed = "    .quad repeated_symbol_0, 1, repeated_symbol_1, 2, repeated_symbol_2 + 8, 3\n"
        self.file.write_text(".section .rodata\npointers:\n" + rows("repeated_symbol")
                             + "widths:\n" + rows("repeated_symbol", ", 16") + "mixed:\n" + mixed)
        self.assertEqual(self.cli("scan")["files"], [])
        report = self.cli("apply", "--tables")
        self.assertEqual(report["files"][0]["rules"], {"irp_quad": 2})
        self.assertGreater(report["verified_net_saved"], 0)
        self.assertEqual(report["definition_cost"], 0)
        output = self.file.read_text()
        self.assertIn("repeated_symbol_\\name\n    .endr\n    .quad 0\n", output)
        self.assertIn("repeated_symbol_\\name, 16\n    .endr\n    .quad 0, 0\n", output)
        self.assertIn(mixed, output)
        self.assertNotIn(".include", output)
        self.assertEqual(self.cli("scan", "--tables")["files"], [])

    def test_index_address_templates_preserve_registers_and_instructions(self):
        in_place = "    shlq $5, %rax\n    leaq table(%rip), %rdx\n    addq %rax, %rdx\n"
        copied = "    movq %r12, %rax\n" + in_place
        unrelated = in_place.replace("addq %rax", "addq %rcx")
        self.file.write_text(
            ".bss\ntable: .space 64\n.text\n"
            + "1:\n" + in_place + "2:\n" + copied + "3:\n" + unrelated + "    ret\n"
        )
        report = self.cli("apply", "-I", HEADERS)
        self.assertGreater(report["verified_saved"], 0)
        self.assertEqual(report["files"][0]["rules"], {"gas_index_addr": 1, "gas_index_addr_copy": 1})
        output = self.file.read_text()
        self.assertIn("gas_index_addr table, $5, %rax, %rdx", output)
        self.assertIn("gas_index_addr_copy table, $5, %r12, %rax, %rdx", output)
        self.assertIn(unrelated, output)
        self.assertEqual(self.cli("scan")["files"], [])

    def test_address_calls_keep_operand_and_call_kind(self):
        direct = "    leaq data(%rip), %rdi\n    call consume\n"
        indirect = "    leaq data(%rip), %rdi\n    call *%rax\n"
        other_register = direct.replace("%rdi", "%rsi")
        self.file.write_text(".section .rodata\ndata: .byte 0\n.text\n"
                             + direct * 6 + indirect + other_register + "    ret\n")
        report = self.cli("apply", "-I", HEADERS)
        self.assertEqual(report["files"][0]["rules"], {"gas_call_addr": 6})
        self.assertEqual(self.file.read_text().count("gas_call_addr data, consume"), 6)
        self.assertIn(indirect + other_register, self.file.read_text())

    def test_string_predicates_keep_result_width_and_call_kind(self):
        predicate = "    leaq suffix(%rip), %rsi\n    call mem_ends_with\n    testl %eax, %eax\n"
        indirect = predicate.replace("call mem_ends_with", "call *%rax")
        full_width = predicate.replace("testl %eax, %eax", "testq %rax, %rax")
        self.file.write_text(".section .rodata\nsuffix: .asciz \".s\"\n.text\n"
                             + predicate * 5 + indirect + full_width + "    ret\n")
        report = self.cli("apply", "-I", HEADERS)
        self.assertEqual(report["files"][0]["rules"], {"gas_test_cstr": 5})
        self.assertEqual(self.file.read_text().count("gas_test_cstr suffix, mem_ends_with"), 5)
        self.assertIn(indirect + full_width, self.file.read_text())

    def test_argument_copies_preserve_order_and_register_count(self):
        sources = ("rdi", "rsi", "rdx", "rcx", "r8", "r9")
        groups = (("rsi", "rdi"), ("r12", "r13", "r14"), ("rbx", "r12", "r13", "r14"),
                  ("r12", "r13", "r14", "r15", "rbx"),
                  ("r12", "r13", "r14", "r15", "rbx", "rbp"))
        odd_order = "    movq %rsi, %r12\n    movq %rdi, %r13\n"
        before = ".text\n" + odd_order + "".join(
            "1:\n" + "".join(f"    movq %{src}, %{dst}\n"
                            for src, dst in zip(sources[:len(dests)], dests, strict=True))
            for dests in groups
        ) + "    ret\n"
        self.file.write_text(before)
        self.assertEqual(self.cli("scan")["files"], [])
        result = self.cli("apply", "-I", HEADERS, "--args")
        self.assertGreater(result["verified_saved"], 0)
        self.assertEqual(result["files"][0]["rules"], {"gas_save_args": len(groups)})
        output = self.file.read_text()
        self.assertIn(odd_order, output)
        for dests in groups:
            self.assertIn("gas_save_args " + ", ".join(dests), output)
        self.assertEqual(self.cli("apply", "-I", HEADERS, "--args")["saved"], 0)

    def test_argument_notes_keep_register_context(self):
        partial = ("    movq %rdi, %r12  # checked by caller, asff: allow\n"
                   "    movq %rsi, %r13\n")
        annotated = ("    movq %rdi, %r12  # path\n    movq %rsi, %r13  # flags\n"
                     "    movq %rdx, %r14\n")
        source = ".text\n" + partial + "1:\n" + annotated * 6 + "    ret\n"
        self.file.write_text(source)
        report = self.cli("apply", "-I", HEADERS, "--args")
        self.assertEqual(report["files"][0]["rules"], {"gas_save_args": 6})
        output = self.file.read_text()
        self.assertIn(partial, output)
        self.assertEqual(output.count("    # %r12 = path\n    # %r13 = flags\n"
                                      "    gas_save_args r12, r13, r14\n"), 6)

    def test_argument_passing_rewrites_in_abi_order(self):
        first = ("    movq %rsi, %rdi  # input\n    movq %rdi, %rsi  # copy first argument\n"
                 "    movq %r12, %rdx\n")
        reversed_order = "    movq %rax, %rsi\n    movq %rcx, %rdi\n"
        self.file.write_text(".text\n" + reversed_order + ("1:\n" + first) * 6 + "    ret\n")
        old = self.root / "old-headers/gas-macros"
        old.mkdir(parents=True)
        original = (HEADERS / "gas-macros/args.inc").read_text()
        (old / "args.inc").write_text(original.split("# Move sources", 1)[0] + ".endif\n")
        self.assertEqual(self.cli("scan", "-I", old.parent, "--installed-only", "--args",
                                  "--only-rule", "gas_pass_args")["files"], [])
        report = self.cli("apply", "-I", HEADERS, "--args", "--only-rule", "gas_pass_args")
        self.assertEqual(report["files"][0]["rules"], {"gas_pass_args": 6})
        self.assertTrue(report["files"][0]["verified"])
        source = self.file.read_text()
        self.assertIn(reversed_order, source)
        self.assertEqual(source.count("    # %rdi = input\n    # %rsi = copy first argument\n"
                                      "    gas_pass_args rsi, rdi, r12\n"), 6)

    def test_explicit_locked_macro_from_another_package(self):
        name = "linux_syscall3"
        spec = "linux::" + name
        guard = "ASMR_REUSE_" + hashlib.sha256(spec.encode()).hexdigest()[:24]
        definition = f""".ifndef {guard}
.equ {guard}, 1
.macro {name} nr, a1, a2, a3
    movq \\nr, %rax
    movq \\a1, %rdi
    movq \\a2, %rsi
    movq \\a3, %rdx
    syscall
.endm
.endif
"""
        include = f"asmr-reuse/linux/{name}.inc"
        header = self.root / ".asmr/include" / include
        header.parent.mkdir(parents=True)
        header.write_text(definition)
        lock = self.root / "asmr.reuse.lock"
        lock_payload = {"versions": {"linux": "0.2.1"}, "files": [{
            "kind": "inc", "name": f"linux/{name}",
            "sha256": hashlib.sha256(definition.encode()).hexdigest(),
        }]}
        lock.write_text(json.dumps(lock_payload))
        old = ".text\n.equ CALL_NR, 10\n" + ("    movq $CALL_NR, %rax\n"
               "    movq %r15, %rdi\n    movq (%rsp), %rsi\n"
               "    movq $5, %rdx\n    syscall\n") * 3
        self.file.write_text(old)
        preview = self.cli("scan", "--macro", spec, "--verify")
        self.assertEqual(preview["files"][0]["rules"], {name: 3})
        self.assertEqual(preview["verified_saved"], preview["saved"])
        self.assertEqual(self.file.read_text(), old)

        self.cli("apply", "--macro", spec)
        new = self.file.read_text()
        self.assertIn(f'.include "{include}"', new)
        self.assertEqual(new.count(f"{name} $CALL_NR, %r15, (%rsp), $5"), 3)
        self.assertEqual(self.cli("apply", "--macro", spec)["saved"], 0)

        self.file.write_text(old)
        header.write_text(definition + "# modified locally\n")
        error = self.cli("apply", "--macro", spec, succeeds=False)
        self.assertIn("does not match asmr.reuse.lock", error)
        lock_payload["files"] = []
        lock.write_text(json.dumps(lock_payload))
        error = self.cli("apply", "--macro", spec, succeeds=False)
        self.assertIn("export is not in asmr.reuse.lock", error)
        self.assertEqual(self.file.read_text(), old)

    def test_discover_locked_variadic_template_groups_only_matching_iterations(self):
        name = "jit/jit_emit_u8s"
        definition = r""".macro jit_emit_u8s buffer, bytes:vararg
    .irp byte, \bytes
        movq \buffer, %rdi
        movq $\byte, %rsi
        call jit_emit_u8
    .endr
.endm
"""
        header = self.root / ".asmr/include/asmr-reuse" / (name + ".inc")
        header.parent.mkdir(parents=True)
        header.write_text(definition)
        lock = {"files": [{"kind": "inc", "name": name, "sha256": hashlib.sha256(definition.encode()).hexdigest()}]}
        (self.root / "asmr.reuse.lock").write_text(json.dumps(lock))

        def writes(register, literals):
            return "".join(f"    movq %{register}, %rdi\n    movq ${value}, %rsi\n    call jit_emit_u8\n"
                           for value in literals)

        source = (".text\n" + writes("r12", ["0x48", "0x89", "0xf8"])
                  + writes("r13", ["7", "8"])
                  + "1:\n" + writes("r13", ["195", "144"]) + "    ret\n")
        self.file.write_text(source)
        report = self.cli("apply", "--locked")
        self.assertEqual(report["files"][0]["rules"], {"jit_emit_u8s": 3})
        self.assertEqual(report["verified_saved"], report["saved"])
        self.assertIn("jit_emit_u8s %r12, 0x48, 0x89, 0xf8\n", self.file.read_text())
        self.assertIn("jit_emit_u8s %r13, 7, 8\n1:\n    jit_emit_u8s %r13, 195, 144\n", self.file.read_text())

    def test_discover_locked_macros_with_indexed_operands(self):
        definition = (
            ".macro copy_pair source:req, dest:req, length=8\n"
            "    movq \\source, %rsi\n"
            "    movq \\dest, %rdi\n"
            "    movq \\length, %rdx\n"
            ".endm\n"
        )
        providers = {
            "memory/copy_pair": definition,
            "memory/constant": ".equ constant, 3\n",
            "memory/nonlinear": ".macro nonlinear\n.if 1\nnop\n.endif\n.endm\n",
        }

        def install_lock():
            files = []
            for name, data in providers.items():
                header = self.root / ".asmr/include/asmr-reuse" / (name + ".inc")
                header.parent.mkdir(parents=True, exist_ok=True)
                header.write_text(data)
                files.append({"kind": "inc", "name": name, "sha256": hashlib.sha256(data.encode()).hexdigest()})
            (self.root / "asmr.reuse.lock").write_text(json.dumps({"files": files}))

        install_lock()
        original = ".text\n" + ("    movq 8(%r12,%r13,8), %rsi\n"
                                 "    movq (%r14), %rdi\n"
                                 "    movq $(4 + 8), %rdx\n") * 3 + "    ret\n"
        self.file.write_text(original)
        report = self.cli("scan", "--verify", "--locked")
        self.assertEqual(report["files"][0]["rules"], {"copy_pair": 3})
        self.assertEqual(report["verified_saved"], report["saved"])
        self.assertEqual(self.file.read_text(), original)
        self.cli("apply", "--locked")
        self.assertEqual(self.file.read_text().count('copy_pair "8(%r12,%r13,8)", (%r14), "$(4 + 8)"'), 3)

        projection = self.root / ".asmr/include/memory/copy.inc"
        projection.parent.mkdir()
        projection.write_text('.include "asmr-reuse/memory/copy_pair.inc"\n')
        import_line = '.include "memory/copy.inc"\n'
        self.file.write_text(original)
        context = self.root / "projection-user.s"
        context.write_text(".if 0\n" + import_line + ".endif\n")
        flags = ("--locked", "--net-positive", "--verify")
        self.assertEqual(self.cli("scan", context, *flags)["files"], [])
        context.write_text(import_line)
        shared = self.cli("scan", context, *flags)
        self.assertEqual(shared["verified_definition_cost"], 0)
        self.assertGreater(shared["verified_net_saved"], 0)
        self.assertEqual(shared["files"][0]["rules"], {"copy_pair": 3})

        self.file.write_text(import_line + original)
        report = self.cli("apply", "--locked", "--net-positive")
        self.assertEqual(report["files"][0]["rules"], {"copy_pair": 3})
        self.assertEqual(report["definition_cost"], 0)
        output = self.file.read_text()
        self.assertTrue(output.startswith(import_line))
        self.assertEqual(output.count(".include "), 1)

        self.file.write_text(original)
        providers["other/copy_pair"] = definition
        install_lock()
        self.assertEqual(self.cli("scan", "--locked")["files"], [])
        report = self.cli("scan", "--verify", "--locked", "--macro", "memory::copy_pair")
        self.assertGreater(report["verified_saved"], 0)
        header = self.root / ".asmr/include/asmr-reuse/memory/copy_pair.inc"
        header.write_text(definition + "# modified locally\n")
        error = self.cli("apply", "--locked", succeeds=False)
        self.assertIn("macro does not match asmr.reuse.lock", error)
        self.assertEqual(self.file.read_text(), original)

    def test_locked_data_macro_accepts_inline_labels(self):
        definition = ('.macro digits label=.Ldefault\n'
                      '\\label:\n'
                      '    .ascii "0123456789abcdef two words"\n'
                      '.endm\n')
        key = "tables/digits"
        header = self.root / ".asmr/include/asmr-reuse" / (key + ".inc")
        header.parent.mkdir(parents=True)
        header.write_text(definition)
        (self.root / "asmr.reuse.lock").write_text(json.dumps({"files": [
            {"kind": "inc", "name": key, "sha256": hashlib.sha256(definition.encode()).hexdigest()},
        ]}))
        directive = '.ascii "0123456789abcdef two words"\n'
        different = 'different: .ascii "0123456789abcdef two  words"\n'
        self.file.write_text(".section .rodata\n"
                             + "first: " + directive
                             + "second:\n    " + directive
                             + "third: " + directive
                             + different)
        report = self.cli("apply", "--locked")
        self.assertEqual(report["files"][0]["rules"], {"digits": 3})
        self.assertGreater(report["verified_saved"], 0)
        output = self.file.read_text()
        self.assertIn("digits first\ndigits second\ndigits third\n", output)
        self.assertIn(different, output)

    def test_local_macros_only_match_after_their_definition_or_include(self):
        open_fd = "    movq $6, %rdi\n    movq $1, %rax\n    syscall\n"
        exit_ok = "    xorl %edi, %edi\n    movl $60, %eax\n    syscall\n"
        inc = self.root / "include" / "local.inc"
        inc.parent.mkdir()
        inc.write_text(
            '.ifndef LOCAL_INC\n.equ LOCAL_INC, 1\n'
            '.macro write_fd fd:req\n    movq \\fd, %rdi\n    movq $1, %rax\n    syscall\n.endm\n'
            '.macro purged\n    cmpq $111, %rdi\n    testq %rdi, %rdi\n.endm\n.purgem purged\n'
            '.endif\n'
        )
        illegal = "    cmpq $111, %rdi\n    testq %rdi, %rdi\n"
        self.file.write_text(
            ".text\n" + open_fd + exit_ok + '.include "local.inc"\n' + open_fd
            + ".macro exit_ok\n" + exit_ok + ".endm\n"
            + exit_ok + illegal
        )
        before = self.file.read_text()
        report = self.cli("scan", "--local", "--net-positive")
        self.assertEqual(report["files"][0]["rules"], {"exit_ok": 1, "write_fd": 1})
        self.assertEqual(report["verified_definition_cost"], 0)
        self.assertGreater(report["verified_net_saved"], 0)
        self.assertEqual(self.file.read_text(), before)
        self.cli("apply", "--local", "--net-positive")
        self.assertEqual(
            self.file.read_text(),
            ".text\n" + open_fd + exit_ok + '.include "local.inc"\n    write_fd $6\n'
            + ".macro exit_ok\n" + exit_ok + ".endm\n    exit_ok\n" + illegal,
        )

    def test_local_macros_follow_nested_includes_and_purge_boundaries(self):
        block = "    movq $28, %rax\n    movq %rax, %rdi\n    syscall\n"
        headers = self.root / "include"
        headers.mkdir()
        (headers / "outer.inc").write_text('.include "inner.inc"\n')
        (headers / "inner.inc").write_text(".macro local_call\n" + block + ".endm\n")
        self.file.write_text(".text\n" + block + '.include "outer.inc"\n'
                             + block + ".purgem local_call\n" + block)
        report = self.cli("apply", "--local", "--net-positive")
        self.assertEqual(report["files"][0]["rules"], {"local_call": 1})
        self.assertGreater(report["verified_net_saved"], 0)
        self.assertEqual(self.file.read_text(), ".text\n" + block + '.include "outer.inc"\n'
                         + "    local_call\n.purgem local_call\n" + block)

    def test_guarded_macro_uses_the_first_reachable_include(self):
        block = "    movq $28, %rax\n    movq %rax, %rdi\n    syscall\n"
        headers = self.root / "include"
        headers.mkdir()
        (headers / "outer.inc").write_text('.include "inner.inc"\n')
        (headers / "inner.inc").write_text(
            ".ifndef INNER_INC\n.equ INNER_INC, 1\n.macro local_call\n" + block + ".endm\n.endif\n"
        )
        early = '.include "outer.inc"\n'
        late = '.include "inner.inc"\n'
        self.file.write_text(".text\n" + block + early + block + late + block)
        report = self.cli("apply", "--local", "--net-positive")
        self.assertEqual(report["files"][0]["rules"], {"local_call": 2})
        self.assertTrue(report["files"][0]["verified"])
        self.assertEqual(self.file.read_text(), ".text\n" + block + early
                         + "    local_call\n" + late + "    local_call\n")

    def test_templates_omit_only_trailing_defaults(self):
        self.file.write_text(
            ".macro push_pair first=%rax, second=%rdi\n    pushq \\first\n    pushq \\second\n.endm\n"
            ".text\n"
            "    pushq %rax\n    pushq %rdi\n"
            "    pushq %rsi\n    pushq %rdi\n"
            "    pushq %rax\n    pushq %rdx\n"
        )
        report = self.cli("apply", "--local", "--net-positive")
        self.assertEqual(report["files"][0]["rules"], {"push_pair": 3})
        self.assertTrue(self.file.read_text().endswith(
            ".text\n    push_pair\n    push_pair %rsi\n    push_pair %rax, %rdx\n"
        ))

    def test_local_branch_templates_match_only_equivalent_conditions(self):
        self.file.write_text(
            ".text\n"
            ".macro limit value, fail\n"
            "    cmpq $9, \\value\n    jae \\fail\n.endm\n"
            "    cmpq $9, %rdi\n    jnc 1f\n"
            "    cmpq $9, %rsi\n    jnb 1f\n"
            "    cmpq $9, %rdx\n    jb 1f\n"
            "    cmpq $9, %r8\n    ja 1f\n"
            "1:\n    ret\n"
        )
        report = self.cli("apply", "--local", "--net-positive")
        self.assertEqual(report["files"][0]["rules"], {"limit": 2})
        self.assertTrue(report["files"][0]["verified"])
        source = self.file.read_text()
        self.assertIn("    limit %rdi, 1f\n    limit %rsi, 1f\n", source)
        self.assertIn("    cmpq $9, %rdx\n    jb 1f\n    cmpq $9, %r8\n    ja 1f\n", source)

    def test_scan_line_preserves_numeric_labels_and_reference_directions(self):
        def loop(start, end, back, newline_target, condition="jge"):
            return (
                f"{start}:\n    cmpq %rsi, %rdi\n    {condition} {end}f\n"
                f"    cmpb $'\\n', (%rdi)\n    je {newline_target}\n    incq %rdi\n"
                f"    jmp {back}\n{end}:\n"
            )

        unsigned = loop(3, 4, "3b", "4f", "jae")
        different_exit = loop(5, 6, "5b", "9f")
        different_back = loop(7, 8, "5b", "8f")
        different_direction = loop(1, 2, "1f", "2f")
        self.file.write_text(
            ".text\n    jmp 1f\n" + loop(1, 2, "1b", "2f")
            + "    jne 2b\n" + loop(23, 24, "23b", "24f")
            + unsigned + different_exit + different_back + different_direction
            + "1:\n9:\n    ret\n"
        )
        result, = self.cli("apply", "-I", HEADERS, "--only-rule", "gas_scan_line")["files"]
        self.assertEqual(result["rules"], {"gas_scan_line": 2})
        self.assertTrue(result["verified"])
        rewritten = self.file.read_text()
        self.assertIn("    jmp 1f\n    gas_scan_line %rdi, %rsi\n    jne 2b\n", rewritten)
        self.assertIn("    gas_scan_line %rdi, %rsi, 23, 24\n", rewritten)
        self.assertIn(unsigned + different_exit + different_back + different_direction, rewritten)

    def test_api_check_rejects_a_byte_identical_rewrite_before_writing(self):
        initial = (
            ".macro save_pair\n    pushq %rax\n    pushq %rdx\n.endm\n"
            ".text\n.globl exported\nexported:\n    pushq %rax\n    pushq %rdx\n"
        )
        self.file.write_text(initial)
        asmr = self.root / "test-asmr"
        asmr.write_text(
            '#!/bin/sh\n'
            'test "$1" = api || exit 2\n'
            'if grep -q "^    save_pair$" "$2"; then\n'
            '    echo ".extern exported # clobber: rax"\n'
            'else\n'
            '    echo ".extern exported # clobber: rax, rdx"\n'
            'fi\n'
        )
        asmr.chmod(0o755)
        self.assertGreater(self.cli("scan", "--local")["verified_saved"], 0)
        with patch.dict(os.environ, {"ASMR_API": str(asmr)}):
            scan = self.cli("scan", "--local", "--api-check")
            self.assertEqual(scan["verified_saved"], 0)
            self.assertIn("generated API differs", scan["verification_errors"][str(self.file)])
            error = self.cli("apply", "--local", "--api-check", succeeds=False)
            self.assertIn("generated API differs", error)
        self.assertEqual(self.file.read_text(), initial)

    def test_api_check_uses_advertised_limit_for_large_sources(self):
        verify_api = runpy.run_path(str(CLI))["verify_api"]
        source = "# " + "x" * (256 << 10) + "\n"
        asmr = self.root / "test-asmr"
        asmr.write_text(
            '#!/bin/sh\n'
            'if [ "$2" = "--max-source-bytes" ]; then echo 4194304; exit; fi\n'
            'echo ".extern exported"\n'
        )
        asmr.chmod(0o755)
        plan = self.file, self.root, source, source, []
        verify_api(plan, asmr)
        stale = self.root / "old-asmr"
        stale.write_text('#!/bin/sh\necho ".extern exported"\n')
        stale.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "source exceeds the asmr api input limit"):
            verify_api(plan, stale)

    def test_discover_with_register_families(self):
        before = """.text
    xorl %eax, %eax
    addq %rax, %rsi
    movb %ah, (%rsp)
1:
    xorl %ebx, %ebx
    addq %rbx, %rdi
    movb %bh, (%rsp)
2:
    xorl %ecx, %ecx
    addq %rcx, %r8
    movb %ch, (%rsp)
3:
    xorl %edx, %edx
    addq %rbx, %r9
    movb %dh, (%rsp)
"""
        self.file.write_text(before)
        self.assertEqual(self.cli("scan", "--discover", "5")["discovered"], [])
        report = self.cli("scan", "--discover", "5", "--vary-registers")
        (candidate,) = report["discovered"]
        self.assertEqual(candidate["matches"], 3)
        self.assertEqual(candidate["pattern"], [
            "xorl %<r1:32>, %<r1:32>",
            "addq %<r1:64>, %<r2:64>",
            "movb %<r1:high8>, (%rsp)",
        ])
        self.assertEqual(self.file.read_text(), before)

    def test_discover_vector_register_aliases_and_widths(self):
        self.file.write_text(".text\n" + "".join(
            f"{i}:\n    vpxor %ymm{a}, %ymm{b}, %ymm{a}\n"
            f"    vextracti128 $1, %ymm{a}, %xmm{lane}\n"
            f"    vmovdqa %xmm{a}, %xmm{b}\n"
            for i, (a, b, lane) in enumerate(((1, 2, 1), (5, 9, 5), (9, 11, 9), (2, 7, 8)), 1)
        ))
        (candidate,) = self.cli("scan", "--discover", "5", "--vary-registers")["discovered"]
        self.assertEqual(candidate["matches"], 3)
        self.assertEqual(candidate["pattern"], [
            "vpxor %<v1:256>, %<v2:256>, %<v1:256>",
            "vextracti128 $1, %<v1:256>, %<v1:128>",
            "vmovdqa %<v1:128>, %<v2:128>",
        ])

    def test_discover_cross_project_ignores_repetition_within_one_package(self):
        shared = ".text\n    xorq %rax, %rax\n    addq %rdx, %rax\n    ret\n"
        local = ".text\n    incq %rdi\n    xorq %rax, %rax\n    ret\n"
        first = self.root / "first"
        second = self.root / "second"
        for project in (first, second):
            project.mkdir()
            (project / "asmr.toml").write_text(f'[package]\nname = "{project.name}"\n')
            (project / "shared.s").write_text(shared)
        for i in range(3):
            (first / f"local{i}.s").write_text(local)
        (first / "another.s").write_text(shared)
        self.file = first
        (candidate,) = self.cli("scan", second, "--discover", "5", "--cross-project")["discovered"]
        self.assertEqual(candidate["matches"], 3)
        self.assertEqual(candidate["projects"], 2)
        self.assertEqual(candidate["project_matches"], {str(first): 2, str(second): 1})
        self.assertEqual(candidate["examples"], [f"{first}/another.s:2", f"{second}/shared.s:2"])

    def test_discover_rip_symbols_keep_identity_addends_and_relocation_modifiers(self):
        self.file.write_text(".text\n" + "".join(
            f"{i}:\n    leaq {first}+0x10(%rip), %rdi\n"
            f"    movq {second}@GOTPCREL(%rip), %rsi\n    ret\n"
            for i, (first, second) in enumerate((('a', 'a'), ('b', 'b'), ('c', 'c'), ('a', 'c')), 1)))
        candidate, = self.cli("scan", "--discover", "5")["discovered"]
        self.assertEqual(candidate["matches"], 3)
        self.assertEqual(candidate["pattern"], ["leaq <symbol1>+0x10(%rip), %rdi",
                                                "movq <symbol1>@GOTPCREL(%rip), %rsi", "ret"])

    def test_discover_short_patterns_with_local_branch_targets(self):
        self.file.write_text(".text\n    testq %rax, %rax\n    jz .Lfirst\n.Lfirst:\n    ret\n"
                             ".Lb:\n    testq %rbx, %rbx\n    je .Lsecond\n.Lsecond:\n    ret\n"
                             ".Lc:\n    testq %rcx, %rcx\n    jz 1f\n1:\n    ret\n"
                             ".Ld:\n    testq %rdx, %rdx\n    jz external\n")
        options = ("--discover", "5", "--vary-registers", "--vary-targets")
        self.assertEqual(self.cli("scan", *options)["discovered"], [])
        (pattern,) = self.cli("scan", *options, "--min-instructions", "2")["discovered"]
        self.assertEqual(pattern["matches"], 3)
        self.assertEqual(pattern["pattern"], ["testq %<r1:64>, %<r1:64>", "je <target1>"])
        self.assertEqual(self.cli("scan", *options, "--min-instructions", "2", "--unmatched")["discovered"], [])

        same = "{target}_start:\n    cmpq $1, %rax\n    je {target}\n    cmpq $2, %rax\n    je {other}\n{target}:\n    ret\n"
        self.file.write_text(".text\n" + "".join(same.format(target=f".Lcase{i}", other=f".Lcase{i}")
                                                    for i in range(3))
                             + same.format(target=".Ldifferent", other=".Lnot_same"))
        patterns = self.cli("scan", *options, "--min-instructions", "4")["discovered"]
        self.assertEqual(len(patterns), 1)
        self.assertEqual(patterns[0]["matches"], 3)
        self.assertEqual(patterns[0]["pattern"][1::2], ["je <target1>"] * 2)

    def test_discover_literal_immediates_preserves_repeated_values(self):
        block = (
            "    movl ${value}, %eax\n    cmpb ${char}, {offset}(%rdi)\n"
            "    jne .Ldone\n    addl ${other}, %eax\n"
        )
        before = ".text\n" + "".join(
            f".L{i}:\n" + block.format(value=value, char=char, offset=offset, other=other)
            for i, (value, char, offset, other) in enumerate((
                ("9", r"'\t'", 4, "13"), ("0x20", "' '", 4, "17"), ("65", "'A'", 4, "19"),
                ("9", "' '", 4, "17"), ("32", "' '", 8, "17"),
                ("(4+5)", r"'\t'", 4, "13"),
            ))
        ) + ".Ldone:\n    ret\n"
        self.file.write_text(before)
        options = ("--discover", "5", "--min-instructions", "4")
        self.assertEqual(self.cli("scan", *options)["discovered"], [])
        candidate, = self.cli("scan", *options, "--vary-immediates")["discovered"]
        self.assertEqual(candidate["matches"], 3)
        self.assertEqual(candidate["pattern"], [
            "movl $<imm1>, %eax", "cmpb $<imm1>, 4(%rdi)", "jne .Ldone", "addl $<imm2>, %eax",
        ])
        self.assertEqual(self.file.read_text(), before)

    def test_dec_accumulate_preserves_operand_order(self):
        step = "    imulq $10, %rax, %rax\n    addq %rcx, %rax\n    incq %rdi\n"
        other = step.replace("addq %rcx, %rax", "addq %rcx, %rdx")
        self.file.write_text(".text\n" + step * 4 + other + "    ret\n")
        report = self.cli("apply", "-I", HEADERS)
        self.assertEqual(report["files"][0]["rules"], {"gas_dec_accumulate": 4})
        self.assertEqual(report["verified_saved"], report["saved"])
        output = self.file.read_text()
        self.assertEqual(output.count("gas_dec_accumulate %rax, %rcx, %rdi"), 4)
        self.assertIn(other, output)

    def test_mmap_template_preserves_the_syscall(self):
        self.file.write_text("""
.text
    movq $9, %rax
    xorq %rdi, %rdi
    movq $4096, %rsi
    movq $3, %rdx
    movq $0x22, %r10
    movq $-1, %r8
    xorq %r9, %r9
    syscall
""".lstrip())
        result = self.cli("apply", "-I", HEADERS)
        self.assertEqual(result["files"][0]["rules"], {"gas_mmap_rw": 1})
        self.assertIn("gas_mmap_rw $4096", self.file.read_text())

    def test_mmap_template_resolves_gas_constant_aliases(self):
        self.file.write_text("""
.include "gas-macros/equ.inc"
gas_equ ABI_, "SYS_MAP, 9", "RW, 1 | 2", "FLAGS, (1 << 5) | 2"
.text
    movq $ABI_SYS_MAP, %rax
    xorq %rdi, %rdi
    movq %rbx, %rsi
    movq $ABI_RW, %rdx
    movq $ABI_FLAGS, %r10
    movq $-1, %r8
    xorq %r9, %r9
    syscall
""".lstrip())
        self.assertEqual(self.cli("scan")["files"], [])
        result = self.cli("scan", "--verify", "-I", HEADERS)
        self.assertTrue(result["files"][0]["verified"])
        result = self.cli("apply", "-I", HEADERS)
        self.assertEqual(result["files"][0]["rules"], {"gas_mmap_rw": 1})
        self.assertIn("gas_mmap_rw %rbx", self.file.read_text())

    def test_mmap_template_does_not_write_after_reassignment(self):
        source = """
.set SYS_MAP, 8
.text
    movq $SYS_MAP, %rax
    xorq %rdi, %rdi
    movq $4096, %rsi
    movq $3, %rdx
    movq $0x22, %r10
    movq $-1, %r8
    xorq %r9, %r9
    syscall
.set SYS_MAP, 9
""".lstrip()
        self.file.write_text(source)
        error = self.cli("apply", "-I", HEADERS, succeeds=False)
        self.assertIn("ELF comparison failed", error)
        self.assertEqual(self.file.read_text(), source)

    def test_opaque_macro_and_conditional(self):
        body = ".macro custom\n" + SOURCE + ".endm\n"
        self.file.write_text(body + ".if 1\n" + SOURCE + ".endif\n")
        self.assertEqual(self.cli("scan")["files"], [])

    def test_guard_with_else_is_opaque(self):
        self.file.write_text(SOURCE.removesuffix(".endif\n") + ".else\n" + SOURCE + ".endif\n")
        self.assertEqual(self.cli("scan")["files"], [])

    def test_comdat_requires_same_section_and_group_symbol(self):
        source = SOURCE.replace("@progbits,demo_one,comdat", "@progbits,other,comdat")
        self.file.write_text(source)
        diff = self.cli("scan", "--diff")["files"][0]["diff"]
        self.assertNotIn("+.gas_comdat demo_one", diff)

    def test_missing_dependency_preserves_source(self):
        self.cli("apply", succeeds=False)
        self.assertEqual(self.file.read_text(), SOURCE)

    def test_workspace_keeps_each_project_include_context(self):
        first, second = (self.root / "libraries" / name for name in ("first", "second"))
        for directory in (first, second, self.root / "build/generated"):
            (directory / "include/gas-macros").mkdir(parents=True)
            (directory / "asmr.toml").write_text(f'[package]\nname="{directory.name}"\n')
            (directory / "source.inc").write_text(SOURCE)
            for name in ("elf.inc", "equ.inc", "nop.inc"):
                (directory / "include/gas-macros" / name).symlink_to(HEADERS / "gas-macros" / name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "--", "libraries", "build"], cwd=self.root, check=True)
        (first / "untracked.inc").write_text(SOURCE)
        self.file = self.root

        report = self.cli("scan", "--workspace", "--verify", "--installed-only")
        self.assertEqual(report["projects_scanned"], 2)
        self.assertEqual(report["files_scanned"], 2)
        self.assertEqual([Path(item["project"]) for item in report["files"]], [first, second])
        self.assertTrue(all(item["verified"] for item in report["files"]))
        self.assertTrue(all((directory / "source.inc").read_text() == SOURCE for directory in (first, second)))
        self.assertIn("cannot be combined", self.cli("apply", "--workspace", "--unit", first / "caller.s",
                                                   succeeds=False))

    def test_workspace_apply_skips_existing_git_edits_and_missing_imports(self):
        first, second, missing = (self.root / name for name in ("first", "second", "missing"))
        for directory in (first, second, missing):
            (directory / "include/gas-macros").mkdir(parents=True)
            (directory / "asmr.toml").write_text(f'[package]\nname="{directory.name}"\n')
            (directory / "source.inc").write_text(SOURCE)
            if directory != missing:
                for name in ("elf.inc", "equ.inc", "nop.inc"):
                    (directory / "include/gas-macros" / name).symlink_to(HEADERS / "gas-macros" / name)
        staged, unstaged = first / "staged.inc", second / "unstaged.inc"
        staged.write_text(SOURCE)
        unstaged.write_text(SOURCE)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Macro Test", "-c", "user.email=test@example.invalid",
                        "commit", "-qm", "fixtures"], cwd=self.root, check=True)
        staged.write_text("# staged work\n" + SOURCE)
        subprocess.run(["git", "add", str(staged)], cwd=self.root, check=True)
        unstaged.write_text("# unstaged work\n" + SOURCE)
        self.file = self.root
        report = self.cli("apply", "--workspace")
        self.assertEqual(report["projects_scanned"], 3)
        self.assertEqual(report["skipped_modified"], [str(staged), str(unstaged)])
        self.assertEqual([Path(item["project"]) for item in report["files"]], [first, second])
        self.assertTrue(all(item["verified"] for item in report["files"]))
        self.assertEqual(staged.read_text(), "# staged work\n" + SOURCE)
        self.assertEqual(unstaged.read_text(), "# unstaged work\n" + SOURCE)
        self.assertEqual((missing / "source.inc").read_text(), SOURCE)
        self.assertIn("gas_nop5", (first / "source.inc").read_text())
        self.assertIn("gas_nop5", (second / "source.inc").read_text())

    def test_source_only_keeps_test_callers_in_verification(self):
        (self.root / "asmr.toml").write_text('[package]\nname="demo"\n')
        include = self.root / "include"
        tests = self.root / "tests"
        include.mkdir()
        tests.mkdir()
        header = self.file.rename(include / self.file.name)
        fixture = tests / "fixture.s"
        original = '.include "demo.inc"\n.text\n' + '    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00\n' * 4
        fixture.write_text(original)
        self.file = self.root
        flags = ("--workspace", "--only-rule", "gas_nop5", "-I", HEADERS)
        all_files = self.cli("scan", *flags)
        self.assertEqual([Path(item["path"]) for item in all_files["files"]], [header, fixture])
        report = self.cli("apply", "--source-only", *flags)
        self.assertEqual(report["files_scanned"], 1)
        (candidate,) = report["files"]
        self.assertEqual(candidate["units"], [str(fixture)])
        self.assertTrue(candidate["verified"])
        self.assertEqual(fixture.read_text(), original)
        self.assertIn("gas_nop5", header.read_text())

    def test_inline_comments_survive_macro_rewrites(self):
        pushes = "".join(f"    pushq %{register}\n" for register in ("r12", "r13", "r14", "r15", "rbp", "rbx"))
        documented = pushes.replace("%r13", "%r13  # Preserve the caller's state")
        documented_twice = documented.replace("%r12", "%r12  # Preserve the saved cursor")
        protected_pushes = "    pushq %r12\n    pushq %r13\n    pushq %r14\n"
        protected = tuple(protected_pushes.replace("%r13", f"%r13  # {marker}")
                          for marker in ("asff: allow", "@mark caller", "asmr-api: preserve"))
        self.file.write_text(".include \"gas-macros/stack.inc\"\n.text\n" + "    nop\n".join(
            [documented, documented_twice, *protected]
        ))
        result = self.cli("apply", "--stack", "--comments", "-I", HEADERS)
        self.assertEqual(result["files"][0]["rules"], {"gas_push": 2})
        self.assertTrue(result["files"][0]["verified"])
        source = self.file.read_text()
        self.assertIn("    gas_push r12, r13, r14, r15, rbp, rbx  # Preserve the caller's state\n", source)
        self.assertIn("    # Step 1 - Preserve the saved cursor\n"
                      "    # Step 2 - Preserve the caller's state\n"
                      "    gas_push r12, r13, r14, r15, rbp, rbx\n", source)
        for block in protected:
            self.assertIn(block, source)

    def test_repeated_template_preserves_comments_from_multiple_iterations(self):
        self.file.write_text(
            ".macro read_words base, slots:vararg\n"
            "    .irp slot, \\slots\n"
            "        movq \\slot, %rax\n"
            "        addq %rax, \\base\n"
            "    .endr\n"
            ".endm\n.text\n"
            "    movq 8(%rsi), %rax  # First word\n    addq %rax, %rdx\n"
            "    movq 16(%rsi), %rax  # Next word\n    addq %rax, %rdx\n"
            "    movq 24(%rsi), %rax\n    addq %rax, %rdx\n    ret\n"
        )
        result, = self.cli("apply", "--local", "--comments", "--only-rule", "read_words")["files"]
        self.assertTrue(result["verified"])
        self.assertEqual(result["rules"], {"read_words": 1})
        self.assertIn("    # Step 1 - First word\n    # Step 3 - Next word\n"
                      "    read_words %rdx, 8(%rsi), 16(%rsi), 24(%rsi)\n", self.file.read_text())

    def test_installed_only_keeps_rewrites_with_available_headers(self):
        installed = self.root / "include/gas-macros"
        installed.mkdir(parents=True)
        (installed / "equ.inc").symlink_to(HEADERS / "gas-macros/equ.inc")

        mixed = self.cli("scan", "--verify")
        self.assertFalse(mixed["files"][0]["verified"])
        self.assertEqual(self.file.read_text(), SOURCE)

        filtered = self.cli("scan", "--verify", "--installed-only")
        self.assertTrue(filtered["files"][0]["verified"])
        self.assertEqual(filtered["files"][0]["rules"], {"gas_enum": 1})
        applied = self.cli("apply", "--installed-only")
        self.assertEqual(applied["files"], filtered["files"])
        self.assertIn(".section .text.demo_one", self.file.read_text())


if __name__ == "__main__":
    unittest.main()
