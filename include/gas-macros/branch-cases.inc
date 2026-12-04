.ifndef GAS_MACROS_BRANCH_CASES_INC
.equ GAS_MACROS_BRANCH_CASES_INC, 1

# Compare ordered immediate/target pairs. Fall through if none matches.
# asmr-api: in: comparison width, value operand, immediate and target pairs | clobber: flags | ret: first matching branch or fallthrough
.macro gas_je_cases width, value, immediate:req, target:req, rest:vararg
    cmp\width\() \immediate, \value
    je \target
    .ifnb \rest
        gas_je_cases \width, "\value", \rest
    .endif
.endm

.endif
