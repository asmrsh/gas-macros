# gas-macros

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
