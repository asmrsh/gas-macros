.ifndef GAS_MACROS_ELF64_INC
.equ GAS_MACROS_ELF64_INC, 1

# Write a 120-byte ELF64 executable header with one RX load segment.
# r8: header buffer, rdi: payload length, optional index: an address suffix such as (%rsi).
# The segment starts at file offset 0. Preserves inputs, clobbers rax and rcx.
.macro gas_elf64_exec_header base, index
    xorq %rcx, %rcx
1:
    movq $0, (%r8,%rcx,8)
    incq %rcx
    cmpq $15, %rcx
    jb 1b

    movl $0x464c457f, 0(%r8)    # e_ident: ELF magic
    movl $0x00010102, 4(%r8)    # ELF64, little-endian, version 1, System V
    movl $0x003e0002, 16(%r8)   # ET_EXEC, EM_X86_64
    movl $1, 20(%r8)            # e_version
    leaq \base + 120\index, %rax
    movq %rax, 24(%r8)          # e_entry
    movq $64, 32(%r8)           # e_phoff
    movl $0x00380040, 52(%r8)    # e_ehsize = 64, e_phentsize = 56
    movw $1, 56(%r8)            # e_phnum

    movl $1, 64(%r8)            # PT_LOAD
    movl $5, 68(%r8)            # PF_R | PF_X
    movq $\base, 80(%r8)        # p_vaddr
    movq $\base, 88(%r8)        # p_paddr
    leaq 120(%rdi), %rax
    movq %rax, 96(%r8)          # p_filesz
    movq %rax, 104(%r8)         # p_memsz
    movq $0x1000, 112(%r8)      # p_align
.endm

.endif
