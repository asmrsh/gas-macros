.ifndef GAS_MACROS_STACK_INC
.equ GAS_MACROS_STACK_INC, 1

# Write registers in instruction order. Pop in reverse save order.
.macro gas_push regs:vararg
    .irp reg, \regs
        pushq %\reg
    .endr
.endm

.macro gas_pop regs:vararg
    .irp reg, \regs
        popq %\reg
    .endr
.endm

.endif
