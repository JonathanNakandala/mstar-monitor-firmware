# A branch or call to an absolute symbol of the same file keeps a relocation (the address in the addend, no symbol), so the
# linker takes the instruction's place off. It was resolved as if the address were an offset in this section, with no
# relocation. A number is still such an offset.
# RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t.o
# RUN: llvm-objdump -d -r %t.o | FileCheck %s

	.set before, 0x2bb96d
	.text
# CHECK:      bg.jal
# CHECK-NEXT: R_AEON_{{PCREL24|168}} *ABS*+0x2bb96d
	bg.jal before
# CHECK-NEXT: bg.j
# CHECK-NEXT: R_AEON_{{PCREL24|168}} *ABS*+0x2bb96d
	bg.j before
# CHECK-NEXT: bg.jal
# CHECK-NEXT: R_AEON_{{PCREL24|168}} *ABS*+0x2845ad
	bg.jal after
# CHECK-NEXT: bg.j
# CHECK-NEXT: R_AEON_{{PCREL24|168}} *ABS*+0x2845b1
	bg.j after+4
# CHECK-NEXT: bn.jal
# CHECK-NEXT: R_AEON_{{PCREL17|32}} *ABS*+0x
	bn.jal before
# CHECK-NEXT: bg.j
# CHECK-NEXT: R_AEON_{{PCREL24|168}} *ABS*+0x2845ad
	.equ equated, 0x2845ad
	bg.j equated
# CHECK-NEXT: bg.jal
# CHECK-NEXT: R_AEON_{{PCREL24|168}} *ABS*+0x2bb971
	bg.jal (before + 4)
# A number is not moved: no relocation.
# CHECK-NEXT: bg.j{{.*}}0x40
# CHECK-NOT:  R_AEON
	bg.j 0x40
	.set after, 0x2845ad
