.ifndef GAS_MACROS_ARGS_INC
.equ GAS_MACROS_ARGS_INC, 1

# Copy SysV integer arguments to the named registers in order.
# asmr-api: in: rdi, rsi, optional rdx, rcx, r8, r9 | clobber: destination registers | ret: arguments in destination registers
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

# Move sources into SysV integer argument registers in the listed order.
# asmr-api: in: two to six source register names | clobber: rdi, rsi, optional rdx, rcx, r8, r9 | ret: ordered copies in argument registers
.macro gas_pass_args first:req, second:req, third=, fourth=, fifth=, sixth=
    movq %\first, %rdi
    movq %\second, %rsi
    .ifnb \third
        movq %\third, %rdx
    .endif
    .ifnb \fourth
        movq %\fourth, %rcx
    .endif
    .ifnb \fifth
        movq %\fifth, %r8
    .endif
    .ifnb \sixth
        movq %\sixth, %r9
    .endif
.endm

.endif
