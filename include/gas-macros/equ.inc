.ifndef GAS_MACROS_EQU_INC
.equ GAS_MACROS_EQU_INC, 1

# Define namespaced constants from a list of "NAME, value" pairs.
.macro gas_equ prefix, pairs:vararg
    .irp pair, \pairs
        .equ \prefix\()\pair
    .endr
.endm

# Define consecutive values starting at first, in the supplied order.
.macro gas_enum prefix, first, names:vararg
    .set .Lgas_enum_\@, \first
    .irp name, \names
        .equ \prefix\()\name, .Lgas_enum_\@
        .set .Lgas_enum_\@, .Lgas_enum_\@ + 1
    .endr
.endm

.endif
