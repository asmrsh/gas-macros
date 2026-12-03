.ifndef GAS_MACROS_TEXT_INC
.equ GAS_MACROS_TEXT_INC, 1

# Define a string and its byte length in the current section.
# gas-macro: match
.macro gas_ascii_len name, text
\name:
    .ascii "\text"
.equ \name\()_len, . - \name
.endm

# As above, with the terminating NUL included in the length.
# gas-macro: match
.macro gas_asciz_len name, text
\name:
    .asciz "\text"
.equ \name\()_len, . - \name
.endm

.endif
