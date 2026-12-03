.ifndef GAS_MACROS_NOP_INC
.equ GAS_MACROS_NOP_INC, 1

# Canonical x86 multi-byte NOP encodings with a fixed displacement field.
.macro gas_nop5
    .byte 0x0f, 0x1f, 0x44, 0x00, 0x00
.endm

.macro gas_nop8
    .byte 0x0f, 0x1f, 0x84, 0x00, 0x00, 0x00, 0x00, 0x00
.endm

.endif
