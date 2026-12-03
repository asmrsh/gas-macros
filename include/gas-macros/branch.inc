.ifndef GAS_MACROS_BRANCH_INC
.equ GAS_MACROS_BRANCH_INC, 1

# Compare immediates in order at width b, w, l or q. Jump on the first match.
.macro gas_je_any width, value, target, immediates:vararg
    .irp immediate, \immediates
        cmp\width\() \immediate, \value
        je \target
    .endr
.endm

.endif
