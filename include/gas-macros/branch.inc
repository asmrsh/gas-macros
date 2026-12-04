.ifndef GAS_MACROS_BRANCH_INC
.equ GAS_MACROS_BRANCH_INC, 1

# Compare immediates in order at width b, w, l or q. Jump on the first match.
# asmr-api: in: width, register or memory operand, target label, comparison immediates | clobber: flags | ret: branch to target on first match, otherwise fall through
.macro gas_je_any width, value, target, immediates:vararg
    .irp immediate, \immediates
        cmp\width\() \immediate, \value
        je \target
    .endr
.endm

# Spaces and horizontal tabs in a line-oriented grammar.
# asmr-api: in: width, register or memory operand, target label | clobber: flags | ret: branch to target on space or tab, otherwise fall through
.macro gas_je_space_tab width, value, target
    gas_je_any \width, "\value", \target, $' ', $'\t'
.endm

# Spaces jump to space. Tabs fall through. Other bytes jump to other.
# gas-macro: match
# asmr-api: in: width, register or memory operand, space label, other label | clobber: flags | ret: branch to space on space, fall through on tab, otherwise branch to other
.macro gas_space_tab_branch width, value, space, other
    cmp\width\() $' ', \value
    je \space
    cmp\width\() $'\t', \value
    jne \other
.endm

# JSON whitespace: space, tab, LF, CR, in that comparison order.
# asmr-api: in: width, register or memory operand, target label | clobber: flags | ret: branch to target on space, tab, LF or CR, otherwise fall through
.macro gas_je_json_space width, value, target
    gas_je_any \width, "\value", \target, $' ', $'\t', $'\n', $'\r'
.endm

# Advance cursor through spaces and tabs in a NUL-terminated byte string.
# Leave the first other byte zero-extended in the 32-bit value register.
# asmr-api: in: cursor register, distinct 32-bit value register | clobber: cursor register, value register, flags | ret: cursor and zero-extended byte at the first non-space, non-tab position
.macro gas_skip_space_tab cursor, value
.Lgas_skip_scan\@:
    movzbl (\cursor), \value
    gas_je_space_tab l, \value, .Lgas_skip_advance\@
    jmp .Lgas_skip_done\@
.Lgas_skip_advance\@:
    incq \cursor
    jmp .Lgas_skip_scan\@
.Lgas_skip_done\@:
.endm

.endif
