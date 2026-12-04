.ifndef GAS_MACROS_LOOP_INC
.equ GAS_MACROS_LOOP_INC, 1

# Advance a 64-bit cursor and branch at or above an unsigned limit.
# gas-macro: match
# asmr-api: in: 64-bit cursor, limit operand, branch target | clobber: cursor and flags | ret: incremented cursor, jumps if cursor >= limit unsigned
.macro gas_inc_jae cursor, limit, target
    incq \cursor
    cmpq \limit, \cursor
    jae \target
.endm

.endif
