# A constant defined below its use gives the same bytes as one defined above it. A word or halfword offset was written without
# dividing it by the size of the access, which addressed another place.
# RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -aeon-allow-unconfirmed=T3 -filetype=obj %s -o %t.o
# RUN: llvm-objdump -d %t.o | FileCheck %s
# RUN: not llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -aeon-allow-unconfirmed=T3 -filetype=obj --defsym BAD=1 %s -o /dev/null 2>&1 | FileCheck --check-prefix=ERR %s

# CHECK: ec 64 00 0a bg.lwz r3,0x8(r4)
	bg.lwz r3,late(r4)
# CHECK-NEXT: ec 64 00 08 bg.sw 0x8(r4),r3
	bg.sw late(r4),r3
# CHECK-NEXT: e8 64 00 09 bg.lhz r3,0x8(r4)
	bg.lhz r3,late(r4)
# CHECK-NEXT: 0c 64 0a bn.lwz r3,0x8(r4)
	bn.lwz r3,late(r4)
# CHECK-NEXT: f0 64 00 08 bg.lbz r3,0x8(r4)
	bg.lbz r3,late(r4)
# CHECK-NEXT: ec 64 80 02 bg.lwz r3,-0x8000(r4)
	bg.lwz r3,lowest(r4)
.ifdef BAD
# ERR: [[#@LINE+1]]:{{.*}}offset 6 is not a multiple of 4
	bg.lwz r3,odd(r4)
# ERR: [[#@LINE+1]]:{{.*}}does not fit
	bg.lwz r3,big(r4)
.endif
	.equ late, 8
	.equ lowest, -0x8000
	.equ odd, 6
	.equ big, 0x8000
# CHECK-NEXT: ec 64 00 0a bg.lwz r3,0x8(r4)
	bg.lwz r3,late(r4)
