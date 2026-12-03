.ifndef GAS_MACROS_ELF_INC
.equ GAS_MACROS_ELF_INC, 1

# Select a COMDAT section. Declare exports and labels in the caller.
# gas-macro: match
.macro .gas_comdat symbol
    .section .text.\symbol,"axG",@progbits,\symbol,comdat
.endm

# gas-macro: match
.macro .gas_rodata_comdat symbol
    .section .rodata.\symbol,"aG",@progbits,\symbol,comdat
.endm

# Keep the names from 0.1.0 usable in existing sources.
.macro gas_comdat symbol
    .gas_comdat \symbol
.endm

.macro gas_rodata_comdat symbol
    .gas_rodata_comdat \symbol
.endm

.endif
