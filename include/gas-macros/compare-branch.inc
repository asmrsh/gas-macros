.ifndef GAS_MACROS_COMPARE_BRANCH_INC
.equ GAS_MACROS_COMPARE_BRANCH_INC, 1

# gas-macro: match
# asmr-api: in: rax, immediate without dollar prefix, target | clobber: flags | ret: jumps when rax differs from immediate
.macro gas_raxne immediate, target
    cmpq $\immediate, %rax
    jne \target
.endm

# Jump when an unsigned byte is outside the inclusive range.
# gas-macro: match
# asmr-api: in: low and high immediates without dollar prefixes, target, byte value default al | clobber: flags | ret: jumps when value is below low or above high
.macro gas_byte_outside low, high, target, value=%al
    cmpb $\low, \value
    jb \target
    cmpb $\high, \value
    ja \target
.endm

.endif
