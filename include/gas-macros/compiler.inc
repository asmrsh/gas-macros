.ifndef GAS_MACROS_COMPILER_INC
.equ GAS_MACROS_COMPILER_INC, 1

# asmr-api: in: symbol, optional alignment exponent or none, optional ELF section prefix | clobber: assembler section | ret: opens an executable function section and sets its symbol type
.macro gas_rust_section symbol, align=4, section=.text
    .section \section\().\symbol,"ax",@progbits
    .ifnc \align,none
        .p2align \align
    .endif
    .type \symbol,@function
.endm

# asmr-api: in: function symbol and end label | clobber: symbol size | ret: sets the ELF function size
.macro gas_rust_size symbol, end
    .size \symbol, \end-\symbol
.endm

.endif
