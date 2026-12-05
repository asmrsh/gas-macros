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

# Set up three SysV arguments for an operation on a fixed-size buffer.
# gas-macro: match
# asmr-api: in: first argument operand, buffer symbol, length immediate | clobber: rdi, rsi, rdx | ret: arguments in rdi, rsi, rdx
.macro gas_span source, label, length
    movq \source, %rdi
    leaq \label(%rip), %rsi
    movq $\length, %rdx
.endm

# gas-macro: match
# asmr-api: in: first argument operand, buffer symbol, 32-bit length immediate | clobber: rdi, rsi, rdx | ret: arguments in rdi, rsi, rdx with zero-extended length
.macro gas_span32 source, label, length
    movq \source, %rdi
    leaq \label(%rip), %rsi
    movl $\length, %edx
.endm

.endif
