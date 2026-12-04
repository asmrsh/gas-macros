.ifndef GAS_MACROS_ARGS_INC
.equ GAS_MACROS_ARGS_INC, 1

# Copy SysV integer arguments to the named registers in order.
.macro gas_save_args first:req, second:req, third=, fourth=, fifth=, sixth=
    movq %rdi, %\first
    movq %rsi, %\second
    .ifnb \third
        movq %rdx, %\third
    .endif
    .ifnb \fourth
        movq %rcx, %\fourth
    .endif
    .ifnb \fifth
        movq %r8, %\fifth
    .endif
    .ifnb \sixth
        movq %r9, %\sixth
    .endif
.endm

.endif
