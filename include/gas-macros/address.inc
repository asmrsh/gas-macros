.ifndef GAS_MACROS_ADDRESS_INC
.equ GAS_MACROS_ADDRESS_INC, 1

# Compute an element address in a RIP-relative table with power-of-two stride.
# gas-macro: match
# asmr-api: in: table symbol, shift operand, index register | clobber: index register, result register, flags | ret: element address in result register
.macro gas_index_addr table, shift, index, result
    shlq \shift, \index
    leaq \table(%rip), \result
    addq \index, \result
.endm

# Preserve the index by scaling a separate scratch register.
# gas-macro: match
# asmr-api: in: table symbol, shift operand, index register | clobber: scratch register, result register, flags | ret: element address in result register
.macro gas_index_addr_copy table, shift, index, scratch, result
    movq \index, \scratch
    shlq \shift, \scratch
    leaq \table(%rip), \result
    addq \scratch, \result
.endm

.endif
