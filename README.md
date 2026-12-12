# gas-macros

<!-- readmeter:views -->
![README](https://github.com/LIghtJUNction/gh-readmeter/releases/download/portfolio-readmeters/repo-1482587130.gif)![README views (estimated)](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fapi.github.com%2Frepos%2FLIghtJUNction%2Fgh-readmeter%2Freleases%2Fassets%2F872186772&query=%24.download_count&label=README%20%E6%9F%A5%E7%9C%8B%E6%AC%A1%E6%95%B0%EF%BC%88%E4%BC%B0%E7%AE%97%EF%BC%89&style=flat-square&labelColor=24292f&color=087f70)
<!-- /readmeter:views -->

A header-only ASMR library for GNU as on x86-64 Linux. The headers define macros and emit no instructions or data when included.

```sh
asmr add gas-macros
```

```asm
.include "gas-macros/equ.inc"
.include "gas-macros/elf.inc"

gas_equ BUFFER_, "CAPACITY, 64", "MASK, BUFFER_CAPACITY - 1"

.gas_comdat example
.globl example
example:
    movq $BUFFER_CAPACITY, %rax
    ret
```

`.gas_comdat symbol` selects `.text.symbol` in a COMDAT group named after the symbol. Keep the export and label visible in the caller. `.gas_rodata_comdat symbol` does the same for a read-only data section. `gas_equ prefix, "NAME, value", ...` defines constants in order with the given prefix.

`gas_enum prefix, first, NAME, ...` gives consecutive values to a list of names. For fixed-size padding, `gas-macros/nop.inc` provides `gas_nop5` and `gas_nop8`, each emitting one x86 NOP of the stated size.

The macros in `gas-macros/text.inc` define a string label and its byte length
(`label_len`) in the current section. `gas_asciz_len` includes the terminating
NUL in that length.

```asm
.include "gas-macros/text.inc"
.section .rodata
gas_ascii_len message, "hello\n"
gas_asciz_len program, "demo"
```

`gas-macros/stack.inc` provides `gas_push r12, r13, r14` and
`gas_pop r14, r13, r12`. Both execute their operands in the given order.
ASFF 0.6.2 checks the stack and saved registers in both macros. Keep raw
stack instructions when supporting older ASFF versions. Pass `--stack` to
`gas-macro scan` or `gas-macro apply` to group consecutive register pushes
and pops. The tool keeps the original register order.

In 0.1.10, `gas-macros/args.inc` provides `gas_save_args r12, r13, r14`. It copies two
through six incoming SysV AMD64 integer arguments in their original register
order. Pass bare destination register names, as with `gas_push`. Use `--args`
in the scanner to find and verify equivalent `movq` sequences. Inline notes
move above the macro call with the original destination register next to each note.
The development version also provides `gas_pass_args r12, r13, r14` for
copying registers into the first three SysV argument slots. The copies execute
in order, including when a source overlaps an earlier destination. Use
`--args --only-rule gas_pass_args` to find those sequences.

In 0.1.10, `gas-macros/clear.inc` provides `gas_clear_qwords count(%rip), 8(%rsp), (%rdi)`.
It stores a zero qword at each address in order and preserves registers and
flags. Pass `--clear` to scan or apply verified replacements for consecutive
zero stores to RIP-relative and single-register addresses.

In 0.1.10, `gas-macros/address.inc` provides
`gas_index_addr table, $5, %rax, %rdx` for a RIP-relative table with 32-byte
entries. It scales the index in place and leaves the element address in
`%rdx`. Use `gas_index_addr_copy table, $5, %r12, %rax, %rdx` to preserve
the index. Pass distinct registers. Both forms set flags with the final
addition, and the scanner matches their instruction sequences automatically.
Use `gas_span %rbx, buffer, 4096` to set `%rdi` to the first argument, `%rsi`
to the buffer address and `%rdx` to its length. `gas_span32` writes `%edx`
for a zero-extended length. Both preserve the original move order.

`gas-macros/call.inc` provides `gas_call_addr label, callee`. It loads the
RIP-relative address of `label` into `%rdi` and directly calls `callee`.
Set any other arguments and satisfy the callee's stack alignment as usual.
Use `gas_test_cstr suffix, mem_ends_with` when the first string is already in
`%rdi`. It passes the address of `suffix` in `%rsi`, calls the predicate,
and tests the 32-bit result. Follow it with `jz` or `jnz` as needed.

`gas-macros/loop.inc` provides `gas_inc_jae %rcx, %r8, .Ldone` to advance
`%rcx`, compare it with `%r8` and jump at or above that unsigned limit.
Use `gas_consume_byte 'x', .Lmismatch` to advance `%rdi` past one matching
byte or branch without advancing. Pass a different cursor as the third operand.
It also provides `gas_scan_line %rcx, %r8` to move the cursor to a newline or a signed exclusive bound. Supply the original numeric labels as the third and fourth arguments when replacing a loop that uses labels other than `1:` and `2:`.

The development version provides `gas_next2 %rcx, %r8, .Lloop` for loops
that advance two cursors or counters before jumping back. The two increments
run in source order and preserve CF. Use `--only-rule gas_next2` to match
the exact sequence.
Use `gas_next %rcx, .Lloop` to advance a single cursor and jump.

`gas-macros/decimal.inc` provides `gas_dec_accumulate %rax, %rcx, %rdi`.
It multiplies the accumulator by 10, adds an already decoded digit, and
advances the cursor by one byte. The caller handles digit validation and
overflow. The scanner verifies replacements against the original instructions.
Use `gas_digit .Linvalid` to decode an ASCII digit in `%eax` and branch if the
result is outside 0–9. Pass another 32-bit register as the second argument.

`gas-macros/mmap.inc` provides `gas_mmap_rw length` for a private anonymous
read/write mapping on Linux x86-64. Pass a byte length such as `$4096` or
`%rbx`. The operand must be independent of `%rax` and `%rdi`. Check the raw
kernel result in `%rax` with `cmpq $-4095, %rax` and `jae` to handle errors.

`gas-macros/elf64.inc` provides `gas_elf64_exec_header base, [(entry_register)]`.
Pass a writable 120-byte buffer in `%r8` and the payload size in `%rdi`.
Pass an address suffix such as `(%rsi)` when that register holds an offset into the payload. The macro emits a
single RX load segment covering the header and payload and clobbers `%rax`
and `%rcx`.

`gas-macros/branch.inc` provides `gas_je_any width, value, target, immediates...`.
It emits a comparison and conditional jump for every immediate, in order.
Use `b`, `w`, `l` or `q` for the operand width.
`gas-macros/branch-cases.inc` provides
`gas_je_cases b, %al, $'h', .Lhelp, $'v', .Lversion` for ordered tests
with individual targets and a fallthrough. Pass `--cases` for verified
rewrites of two or more tests with different targets.
`gas-macros/compare-branch.inc` provides
`gas_raxne 4, .Lmismatch` to compare `%rax` against an immediate and
branch on inequality. The comparison and its flags are preserved.
Use `gas_byte_outside '0', '9', .Linvalid` to branch when `%al` is outside an
inclusive unsigned range. Pass a different byte operand as the fourth argument.
Both checks jump to the same target.

From 0.1.9, `gas_je_space_tab width, value, target` compares space and tab.
`gas_je_json_space width, value, target` compares space, tab, LF and CR.
The scanner recognizes raw branches and `gas_je_any` invocations in exactly
those orders. `gas_skip_space_tab cursor, value` advances a pointer through
spaces and tabs in a NUL-terminated string and leaves the first other byte
zero-extended in a 32-bit register. Use distinct registers for cursor and value.
All three macros are available as individual ASMR imports.

In 0.1.10, `gas_space_tab_branch width, value, space, other` branches to `space`
for a space and to `other` for any value besides space or tab. A tab falls through.
The scanner recognizes equivalent character and numeric immediates in this sequence.

`gas-macros/test-branch.inc` provides `gas_test_jz`, `gas_test_jnz`,
`gas_test_js`, `gas_test_jl` and `gas_test_jle` for a register test followed by a
conditional jump. Each takes the width (`b`, `w`, `l` or `q`), register and target. The scanner matches
the exact test and jump pair, including equivalent `je` and `jne` spellings.

```asm
.include "gas-macros/branch.inc"
    gas_je_any b, %al, .Lspace, $' ', $'\t', $'\n', $'\r'
```

Install just one macro with ASMR. From 0.1.7, the generated headers for the
COMDAT aliases include their underlying macro definitions.

```sh
asmr reuse add gas-macros::gas_comdat
```

```asm
.include "asmr-reuse/gas-macros/gas_comdat.inc"
gas_comdat example
```

## Find and apply macros

Run the CLI from this checkout with Python 3, Git and GNU binutils. It scans GNU as `.s` and `.inc` files. The optional `--encoding` flag uses `tiktoken`. Without it, the tool measures UTF-8 bytes. Verified scans and `apply` use GNU as to resolve named constants such as `.equ` and `gas_equ` values when matching fixed immediate operands.

```sh
./bin/gas-macro scan ../asmr ../std --encoding o200k_base --discover 10
./bin/gas-macro scan ../example/src/main.s --verify --diff
./bin/gas-macro apply ../example/src/main.s
./bin/gas-macro apply ../example/include/shared.inc --unit ../example/src/main.s
```

Use `scan` for read-only suggestions. `--discover` reports repeated instruction sequences and sample locations for future macros. `--json` reports per-file savings, the cost of reading the referenced macro definitions once, and verification results when requested.
Use `--tail-jumps` to compact a COMDAT section, annotated label and direct
tail jump into `gas_tail symbol, target`. The annotation moves onto the
invocation. Keep the symbol's `.globl` declaration for a public entry.
With `--suggest-imports --json`, `suggested_import_stats` counts selected matches
and changed files for each missing export. It estimates source savings including
the sparse include line, before accounting for the macro definition and verification.
With `--net-positive`, missing exports stay visible for review. The totals
`definition_cost` and `net_saved` are `null` while a candidate needs a sparse
definition that is unavailable locally.
Use `scan --workspace DIRECTORY` to find projects by `asmr.toml` and scan
them together. It skips hidden directories and common build or vendor trees.
Discovery stops at each project root and uses its normal assembly file
selection, including Git tracking for checkouts.
Add `--source-only` to limit candidates to each project's `src/` and `include/`.
With `--verify`, workspace scans verify a candidate header through every tracked
same-project `.s` file that reaches it through literal `.include` directives.
JSON reports list those units. Headers with no callers in the scan are checked
on their own.
Use `gas-macro apply --workspace DIRECTORY --net-positive --encoding o200k_base`
to apply verified edits across projects. Workspace apply uses each project's
available dependencies and skips source files with staged or unstaged Git edits.
The JSON report lists skipped edits under `skipped_modified`.
Add `--asff-check` to lint the proposed assembly units before writing.
Set `ASMR_ASFF` to select the checker used by the project. A checker failure
aborts apply before any source files are written.
Pass `--skip-failed` with apply to keep independently verified replacements
when another candidate fails. Rewrites that share assembly units with a
failed joint verification are kept out of the batch. The report lists the
rejections and counts only applied edits. With `--net-positive`, the scanner
rechecks savings after rejections and keeps profitable verified groups intact.
Pass `--only-rule NAME` to limit a scan or apply to a rule shown in the report.
Repeat it to select several rules. Optional rules still use their feature flags,
for example `--strings --only-rule irp_asciz`.
Use `--compact-includes` to group adjacent sparse includes, or includes
added by the same verified rewrite, using an installed projection header.
The projection must cover exactly those locked files.
Use `scan --suggest-imports` to see matching bundled templates that need a
sparse import. The report groups exact export names by project and marks
their replacements as unverified. Check the exports with `asmr reuse plan`
before adding them, then rerun the verified scan with the installed headers.
The verified JSON report lists the direct sparse exports selected by
replacements in `used_sparse_exports`, including already visible imports.
Use the list to narrow a trial batch of imports. Existing code can use other
exports independently of the reported replacements.
For selected headers, pass `--callers` to discover and verify their tracked
assembly callers in the project. This also works with `apply`.
When edits share a caller, the verifier also assembles that caller with all
its proposed edits together. A joint mismatch prevents `apply` from writing.
Use `--installed-only` when scanning or applying across projects with different
dependencies. It considers imports available on each project's include paths or
listed in its sparse lock. A locked header still needs to pass verification.
Add `--comments` to retain ordinary inline comments when replacing instructions.
A single comment follows the macro call. Several comments appear above the
call in source order, labeled with their original step numbers. Tool
annotations such as `# asff: allow` stay attached to their original instructions.
Linear templates can match `label: .ascii "..."` on one line or on separate
lines. The scanner omits trailing parameters when their captured operands
equal the declared defaults, and keeps spaces inside string literals significant.
It matches equivalent x86 conditional jump spellings, such as `je` and
`jz`, while keeping branch targets and conditions significant.
Templates may capture a numeric label with `\label:` and refer to the same
number with `\label\()f` or `\label\()b`. Expansion keeps the original
label numbers and reference directions.
The branch templates also accept GNU as memory operands, including indexed
addresses. For example, `gas_je_any b, "1(%rdi,%rsi,2)", 1f, $'x', $'X'`
keeps both reads from the original compare-and-branch sequence.
Locked templates with literal registry constants also match equal immediates.
For example, `--macro std::std_write --verify` can match a write sequence
that loads `$1` or an equivalent local alias instead of `$LINUX_WRITE`.
ELF verification checks the actual expansion, including any local overrides.
Use `--strings` to group consecutive `.asciz` declarations such as
`op_mov: .asciz "mov"`, `reg_rax: .asciz "%rax"`, or `dir_text: .asciz ".text"` into native GAS `.irp`
lists. Each group uses one consistent label prefix and string prefix. This
rewrite keeps the label names and adds no macro header dependency.
Use `--tables` to group consecutive `.quad` symbol lists and symbol/integer pairs
with a shared symbol prefix and a fixed integer value. The native GAS `.irp`
list keeps entry order and trailing zero sentinels without adding a header.
Use `--data-runs` to pack consecutive integer literals with the same data
directive into short rows. Labels, alignment directives and symbolic entries
stay in place. Uniform rows can use `.fill` or `.zero` when shorter.
Use `--repeat-data` to emit identical labeled read-only tables through local
GAS macros. Each table still emits its bytes at its original label.
Use `--cfi-runs` to group adjacent CFA and saved-register directives into
local GAS macros. Their positions relative to machine instructions stay the
same, and ELF verification checks the emitted unwind records byte for byte.
Select `--cfi-runs --only-rule cfi_stack` to group consecutive pushes or pops
with their regularly spaced CFA offsets. Each offset stays immediately after
its corresponding instruction.
Use `--globals` to group public COMDAT declarations or compiler-generated
per-function ELF declarations into native `.globl` lists.
This rule preserves the entry labels and declarations. Its ELF check compares
code, data, symbols, groups and relocation targets even when the assembler
reorders symbol indexes. Use a current ASMR and ASFF for `--api-check` and
`--asff-check` on these lists.
Use `--rust-call-aliases` on generated Rust assembly to abbreviate repeated
direct calls to a local Rust function. The tool derives a readable GAS alias
using GNU `c++filt`, then verifies emitted code, symbols and relocations.
Use `--rust-declarations` to group compiler-generated function section, type
and size directives into local GAS macros. The rewrite also handles public FFI
symbols and keeps their names, section flags, alignment and size expressions.
The report also gives net savings after reading those definitions. Verified
net savings count only the definitions needed by verified rewrites.
Add `--net-positive` to skip groups that would cost more than they save.
Identical definition sets are counted once across the input files.
Definitions already included above a replacement add no cost.
Use `--encoding o200k_base` to make selection token-based.
Discovery with `--vary-registers` preserves SIMD widths and recognizes
XMM, YMM and ZMM aliases of the same register.
Use `--local` to match project macro templates defined in the source or in
project headers it already includes, including nested headers. The scanner
keeps calls between the definition and a top-level `.purgem` in the source,
skips ambiguous names, and verifies the resulting ELF. It does not add
another include for these calls.
Use `--api-check` to compare the generated `asmr api` output for each file
in addition to the ELF comparison. This catches changes to source-level
inference even when the object is identical. The option uses `asmr` on
`PATH` or the executable specified by `ASMR_API`.
The scanner ranks candidate macro includes by measured savings with their
import cost and chooses non-overlapping substitutions within each group.
If another scanned file already includes the same header with identical
contents, the batch-context estimate only charges for the new include lines.
Add `--vary-registers` to find sequences that use different general-purpose
registers. A placeholder such as `%<r1:32>` means the 32-bit operand of register
slot 1. The 64-bit operand in that family uses the same slot number.
Add `--cross-project` to a discovery scan covering several projects to show
only patterns shared by two or more directories with their own `asmr.toml`.
The report prioritizes patterns by project count and shows distinct projects
in its examples.

The development version exposes the generated-code macros through
`gas-macros/compiler.inc` and `gas-macros/cfi.inc`. The first provides
`gas_rust_section` and `gas_rust_size` for ELF function declarations. The second
provides `gas_cfi_push`, `gas_cfi_pop`, `gas_cfi_save` and `gas_cfi_offsets`
for call-frame information. The CLI embeds these same definitions when
rewriting standalone generated files.
Use `--shared-compiler-macros` to replace those embedded definitions in
standalone `.s` files with identical installed sparse exports. The scanner
checks the lock digest, keeps the original definition position and preserves
any `.purgem` directives.
Use `--min-instructions 2` to include pairs, or raise the minimum up to five.
Add `--vary-targets` to group local branch targets such as `.Ldone` and `1f`.
Within one pattern, repeated targets share a placeholder and distinct targets
keep distinct placeholders. These options affect discovery only.
Add `--vary-immediates` to group numeric and character immediates. Equal
literal values in a pattern share one `$<immN>` placeholder. Symbolic
expressions and memory displacements keep their original spelling.
Add `--unmatched` to omit sequences already covered by a recognized macro
template. Discovery can recognize a template even when the project has yet to
install its exported header.

On ASMR builds with task support, `asmr task macro` is also available from this checkout.

`apply` assembles both versions of each candidate and compares the ELF objects after removing the macro headers' private include-guard symbols. It writes files after every candidate in the invocation passes. Add `gas-macros` as a project dependency and run `asmr sync` before applying. The CLI uses each project's `include` and `.asmr/include` directories. Pass `-I` for additional include paths. To verify one header that needs definitions from its caller, pass `--unit` for each GNU as source that reaches it through literal `.include` directives. Each listed unit must assemble and read the candidate. Run the project's normal build and tests after editing a public header.

For a project that imports individual macros, the CLI reads `asmr.reuse.lock` and emits includes under `asmr-reuse/gas-macros/`. Verification checks the SHA-256 of each selected macro and its included exports before comparing ELF. Run `asmr sync` if a locked header needs to be restored.

Use `--macro PACKAGE::MACRO` to match an already locked macro template from any
package. Repeat the option to select several macros. The scanner reads the
installed export and checks its hash and locked includes before using its GAS
body as a template. For example, after locking `linux::linux_syscall3`:

```sh
gas-macro scan src/main.s --macro linux::linux_syscall3 --verify --diff
```

Use `--locked` to discover templates from installed sparse exports in
each project's lockfile. This works across projects without contacting the
registry. If several packages define the same macro, name the provider with
`--macro PACKAGE::MACRO`. Run `asmr sync` if a locked header is missing.
For ASMR-generated compatibility headers, the scanner checks which sparse
exports the header includes and imports additional locked exports as needed.
Use `asmr reuse match --macros local.inc` to look for identical definitions
published under other names on a registry with macro fingerprints.

To teach the CLI a new template, put `# gas-macro: match` directly above its GAS
`.macro` in `include/gas-macros/`. The body can be linear or consist of a
single `.irp` over the final `:vararg` parameter. A repeated template groups
consecutive iterations with identical fixed arguments. A quoted parameter
matches one quoted GAS string. Write displacements as
`(\offset+0)(%rdi)` and `(\offset+8)(%rdi)` to pass a single numeric offset
for a set of memory operands. Every matched displacement must imply the same
offset, and each address must preserve the stated registers and scale.
Constant batches use the `gas_equ` and
`gas_enum` rules. In consumer source, the scanner skips macro definitions,
repeat bodies and conditional branches, except for a header's outer guard.
