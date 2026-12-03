.ifndef GAS_MACROS_MMAP_INC
.equ GAS_MACROS_MMAP_INC, 1

# Linux x86-64 mmap(NULL, length, PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0).
# Supply a length operand independent of %rax and %rdi. Returns the raw result in %rax.
# Overwrites %rdi, %rsi, %rdx, %r10, %r8, %r9, %rcx and %r11.
# gas-macro: match
.macro gas_mmap_rw length
    movq  $9, %rax
    xorq  %rdi, %rdi
    movq  \length, %rsi
    movq  $3, %rdx
    movq  $0x22, %r10
    movq  $-1, %r8
    xorq  %r9, %r9
    syscall
.endm

.endif
