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

.endif
