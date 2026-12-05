.ifndef GAS_MACROS_DECIMAL_INC
.equ GAS_MACROS_DECIMAL_INC, 1

# Accumulate one decoded decimal digit and advance the input cursor.
# gas-macro: match
# asmr-api: in: accumulator register, digit register, cursor register | clobber: accumulator register, cursor register, flags | ret: updated accumulator and cursor
.macro gas_dec_accumulate accumulator, digit, cursor
    imulq $10, \accumulator, \accumulator
    addq \digit, \accumulator
    incq \cursor
.endm

# Decode an ASCII digit in place and branch if the result is outside 0..9.
# gas-macro: match
# asmr-api: in: invalid target, 32-bit register containing an ASCII byte default eax | clobber: value register, flags | ret: value minus ASCII zero, branches when the unsigned result exceeds nine
.macro gas_digit target, value=%eax
    subl $'0', \value
    cmpl $9, \value
    ja \target
.endm

.endif
