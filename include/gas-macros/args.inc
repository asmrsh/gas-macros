.ifndef GAS_MACROS_ARGS_INC
.equ GAS_MACROS_ARGS_INC, 1

# Copy a prefix of the SysV AMD64 integer argument registers in order.
# Supply bare destination register names, as with gas_push.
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
