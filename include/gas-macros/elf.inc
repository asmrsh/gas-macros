.ifndef GAS_MACROS_ELF_INC
.equ GAS_MACROS_ELF_INC, 1

# Select a COMDAT section. Declare exports and labels in the caller.
.macro gas_comdat symbol
    .section .text.\symbol,"axG",@progbits,\symbol,comdat
.endm

.macro gas_rodata_comdat symbol
    .section .rodata.\symbol,"aG",@progbits,\symbol,comdat
.endm

.endif
