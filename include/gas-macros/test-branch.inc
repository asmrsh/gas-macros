.ifndef GAS_MACROS_TEST_BRANCH_INC
.equ GAS_MACROS_TEST_BRANCH_INC, 1

# Test a register at width b, w, l or q, then branch on the resulting flags.
# gas-macro: match
# asmr-api: in: test width, register, branch target | clobber: flags | ret: jumps when the register is zero
.macro gas_test_jz width, value, target
    test\width\() \value, \value
    jz \target
.endm

# gas-macro: match
# asmr-api: in: test width, register, branch target | clobber: flags | ret: jumps when the register is nonzero
.macro gas_test_jnz width, value, target
    test\width\() \value, \value
    jnz \target
.endm

# gas-macro: match
# asmr-api: in: test width, register, branch target | clobber: flags | ret: jumps when the sign bit is set
.macro gas_test_js width, value, target
    test\width\() \value, \value
    js \target
.endm

# gas-macro: match
# asmr-api: in: test width, register, branch target | clobber: flags | ret: jumps when the signed value is negative
.macro gas_test_jl width, value, target
    test\width\() \value, \value
    jl \target
.endm

# gas-macro: match
# asmr-api: in: test width, register, branch target | clobber: flags | ret: jumps when the signed value is nonpositive
.macro gas_test_jle width, value, target
    test\width\() \value, \value
    jle \target
.endm

.endif
