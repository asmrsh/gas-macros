.ifndef GAS_MACROS_CFI_INC
.equ GAS_MACROS_CFI_INC, 1

# asmr-api: in: CFA offset after the first push, ordered register names | clobber: rsp, stack and unwind state | ret: saved registers with a CFA update after each push
.macro gas_cfi_push cfa:req, regs:vararg
    .set .Lgas_cfa\@, \cfa
    .irp reg, \regs
        pushq %\reg
        .cfi_def_cfa_offset .Lgas_cfa\@
        .set .Lgas_cfa\@, .Lgas_cfa\@+8
    .endr
.endm

# asmr-api: in: CFA offset after the first pop, ordered register names | clobber: rsp, listed registers and unwind state | ret: restored registers with a CFA update after each pop
.macro gas_cfi_pop cfa:req, regs:vararg
    .set .Lgas_cfa\@, \cfa
    .irp reg, \regs
        popq %\reg
        .cfi_def_cfa_offset .Lgas_cfa\@
        .set .Lgas_cfa\@, .Lgas_cfa\@-8
    .endr
.endm

# asmr-api: in: saved register and positive CFA offset | clobber: unwind state | ret: records the saved register at the negative offset from the CFA
.macro gas_cfi_save reg=%rbp, cfa=16
    .cfi_def_cfa_offset \cfa
    .cfi_offset \reg, -\cfa
.endm

# asmr-api: in: quoted register and signed CFA offset pairs | clobber: unwind state | ret: records saved register locations
.macro gas_cfi_offsets offsets:vararg
    .irp offset, \offsets
        .cfi_offset \offset
    .endr
.endm

.endif
