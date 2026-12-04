.ifndef GAS_MACROS_COMPARE_BRANCH_INC
.equ GAS_MACROS_COMPARE_BRANCH_INC, 1

# gas-macro: match
# asmr-api: in: rax, immediate without dollar prefix, target | clobber: flags | ret: jumps when rax differs from immediate
.macro gas_raxne immediate, target
    cmpq $\immediate, %rax
    jne \target
.endm

.endif
