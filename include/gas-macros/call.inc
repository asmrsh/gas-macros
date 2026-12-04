.ifndef GAS_MACROS_CALL_INC
.equ GAS_MACROS_CALL_INC, 1

# Pass a RIP-relative address as the first SysV argument to a direct call.
# gas-macro: match
# asmr-api: in: address symbol, callee symbol | clobber: rdi and the callee's clobbers | ret: the callee's result
.macro gas_call_addr address, callee
    leaq \address(%rip), %rdi
    call \callee
.endm

# Test a two-string predicate with an existing string in %rdi and a static second argument.
# gas-macro: match
# asmr-api: in: rdi, address symbol, callee symbol | clobber: rsi, flags and the callee's clobbers | ret: the callee's result, ZF set if eax is zero
.macro gas_test_cstr address, callee
    leaq \address(%rip), %rsi
    call \callee
    testl %eax, %eax
.endm

.endif
