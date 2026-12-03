.ifndef GAS_MACROS_EQU_INC
.equ GAS_MACROS_EQU_INC, 1

# Define namespaced constants from a list of "NAME, value" pairs.
.macro gas_equ prefix, pairs:vararg
    .irp pair, \pairs
        .equ \prefix\()\pair
    .endr
.endm

.endif
