.ifndef GAS_MACROS_CLEAR_INC
.equ GAS_MACROS_CLEAR_INC, 1

# Store zero to each qword address in order. Preserves registers and flags.
# asmr-api: in: destination addresses | clobber: none | ret: zero at each destination address
.macro gas_clear_qwords addresses:vararg
    .irp address, \addresses
        movq $0, \address
    .endr
.endm

.endif
