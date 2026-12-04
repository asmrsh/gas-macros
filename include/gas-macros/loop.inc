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

# Consume a byte at the cursor when it matches the immediate.
# gas-macro: match
# asmr-api: in: byte immediate without dollar prefix, mismatch target, 64-bit cursor default rdi | clobber: cursor on match and flags | ret: jumps on mismatch or advances cursor by one
.macro gas_consume_byte byte, mismatch, cursor=%rdi
    cmpb $\byte, (\cursor)
    jne \mismatch
    incq \cursor
.endm

# Stop at a newline byte or the signed upper bound without reading past it.
# gas-macro: match
# asmr-api: in: 64-bit cursor, exclusive limit, optional numeric loop and exit labels | clobber: cursor and flags | ret: cursor at newline or at or above the signed limit
.macro gas_scan_line cursor, limit, loop=1, done=2
\loop:
    cmpq \limit, \cursor
    jge \done\()f
    cmpb $'\n', (\cursor)
    je \done\()f
    incq \cursor
    jmp \loop\()b
\done:
.endm

.endif
