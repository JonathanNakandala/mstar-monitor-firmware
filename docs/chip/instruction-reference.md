# Instruction reference

What each instruction of the [main processor](processors.md#the-main-processor-aeon-r2), AEON R2, does. An instruction is one
small step of a program, such as "add these two numbers". The first part is for reading a listing. After it come the instructions
that are understood, and then, apart from them, those that are not.

The meanings describe what this project's [emulator](../tools/emulator.md) does. No monitor was used to check them one by one:
[how far to trust that](../how/emulator-trust.md#the-processor). How often each occurs:
[Which instructions are used](instructions.md).

## Reading a listing

A number such as `0xA0205E94`, or a register number passed to a function, is a hardware register: look it up in the
[register reference](register-reference.md).

A listing is machine code written out as text, one instruction on a line. `emu decode` prints this for a small made-up loop:

```text
0x00300000  986a      bt.movi    r3,0xa
0x00300002  0c810a    bn.lwz     r4,0x8(r1)
0x00300005  40841c    bn.add     r4,r4,r3
0x00300008  9c7f      bt.addi    r3,-0x1
0x0030000a  2063ee    bn.bnei    r3,0x0,300005
0x0030000d  0c8108    bn.sw      0x8(r1),r4
0x00300010  8529      bt.jr      r9
```

The columns are the address, the bytes in memory, the name and the operands (what the instruction works on). Read line by line:
put 10 into `r3`; load a number from memory into `r4`; add `r3` to `r4`; take 1 from `r3`; go back to `300005` unless `r3` is now 0;
store `r4` back; return.

### The names

The part before the dot gives the length.

| Start of the name | Length |
|---|---|
| `bt.` | 2 bytes |
| `bn.` | 3 bytes. Eight 64-bit floating-point forms are 4 bytes |
| `bg.` | 4 bytes |
| `mv.` | 4 bytes (vector instructions) |

A short form does the same as a long one, with smaller constants. Some letters after the dot often mean the same:

| Letters | Meaning | Example | Watch out |
|---|---|---|---|
| `b`, `h`, `w` after `l` or `s` | 8, 16 or 32 bits of memory: a byte, a half word, a word | `lbz`, `sh`, `lwz` | `b` also starts the branches (`beq`), and ends `subb`, where it means borrow |
| `z`, `s` | Zero-extended or sign-extended: how a short number is widened to 32 bits (with zeros, or keeping a negative number negative) | `lbz`, `lbs`, `extbz` | `z` in `clz` means zero bits |
| `i` at the end | One operand is a constant written in the instruction | `addi`, `sfeqi` | `cmovri` and `cmovir` use `r` and `i` for the order of register and constant |
| `u`, `s` in compares and division | Numbers read as unsigned (never negative) or signed | `divu`, `sfgtui`, `sfgts` | `_s` at the end, as in `add_s`, is something else |
| `sf` | "Set flag": a compare | `sfeq` | |

### Operands

| Written | Meaning |
|---|---|
| `r0` to `r31` | A register: one of 32 places for a 32-bit number inside the processor. `rD` usually receives the result, `rA` and `rB` are read. What each register is [used for](processors.md#registers-and-calling-convention) |
| `0xa`, `-0x1` | A constant, in hexadecimal (base 16) with its sign: `0xa` is 10 |
| `0x8(r1)` | The memory at the address `r1` + 8. The number in front is the offset, in bytes |
| `300005` | Where a branch or jump goes: an address, in hexadecimal without `0x` |

A constant is either **signed** (it can be negative; `-0x1` stands for the 32-bit pattern `0xffffffff`) or **unsigned** (0 and up).
The limits are given for each instruction below. An assembler refuses a constant outside them.

### The bytes of an instruction

![The bits of nine instructions, divided into fixed bits, registers, constants and distances, with the bytes below: bt.add 8C 83, bt.addi 9C 7F, bn.add 40 85 1C, bn.lhz 08 A4 07, bn.beqi 20 60 48, bg.movhi C0 60 05 C1, bg.lwz EC C4 12 36, bg.beqi D0 65 FE C2, bg.jal E4 00 20 00. First bits 100 mean 2 bytes, 0 means 3, 101 and 11 mean 4](images/instruction-layout.svg)

* **The first byte settles the length**, so a listing can be read from any correct starting point. From a wrong one, everything after it
  may look like other instructions for a while.
* **The first 6 bits** are the main group. Many groups hold several instructions, told apart by the last bits, as in `bn.lhz`.
* **Offsets are stored divided by the size** of what is loaded: 6 is stored as 3 in `bn.lhz`. That is why they must be multiples.
* **The fields come from the instruction table** that the emulator and the compiler use. These nine forms were all run by the Dell's
  program in the emulator, and the project's disassembler reads the nine examples back as shown. The order of the bytes and the
  length hold for every form in the table; what an unused form does can still be unknown.

### The flag

The flag is a single yes-or-no bit. A compare (`sf...`) sets or clears it. A later `bn.bf` ("branch if flag"), `bn.bnf` or `bn.cmov...`
acts on it. A second bit, the **carry**, records that an addition went past 32 bits, or that a subtraction had to borrow.

## Traps for readers

* **A branch counts from its own address.** The listing shows where it goes. In the bytes it is stored as a distance from the start of
  the branch itself, not from the next instruction. There is no delay slot: the instruction after a branch is not run when the branch
  is taken.
* **Additions change the carry, not the flag.** `add`, `addi`, `sub` and their relatives set the carry. The compare flag changes only
  with a compare, or when the status register is written.
* **A compare-and-branch such as `bn.bnei` does not use the flag.** It compares and branches in one step.
* **An unsigned compare with a negative constant** first widens the constant with its sign. `bn.sfgtui r3,-0x1` asks whether `r3` is
  above `0xffffffff`, which never is.
* **`andi` and `ori` take unsigned constants, `addi` and `xori` signed ones.**
* **There is no "less than" compare or branch.** The assembler accepts `bn.sflts r3,r4` and writes `bn.sfgts r4,r3`: the operands change places.
* **Data is little-endian.** A load of 32 bits takes the byte at the lowest address as the lowest 8 bits. The bytes of an instruction
  itself are read the other way, most significant first.
* **Offsets of 16-bit and 32-bit loads and stores are printed in bytes**, and must be multiples of 2 and 4. The emulator also accepts
  an address that is not a multiple, unless told to refuse it; what the chip does is not established.
* **Dividing by zero** stops the emulator. With a switch it raises an exception, as the vendor's simulator does.
* **No instruction gives the remainder of a whole-number division.** Programs divide, multiply back and subtract.
* **`r0` is 0 by agreement only.** Programs keep it at 0; the emulator does not force it.

## Understood

**The rule.** An instruction is here when all of this is true: the emulator runs it without a switch and does something for it (or it
does nothing by design); no two sources disagree about it; and it was run by the Dell's program in the emulator, or compared with the
vendor's simulator. A **†** after the operands means the second half only: the firmware ran it, and nothing compared the result.

<!-- begin generated: counts -->

| Section | Instructions |
| --- | --- |
| [Understood](#understood) | 115 |
| — of these only run by the firmware, never compared (†) | 30 |
| [The emulator acts on it, nothing checks it](#acted-on-but-not-checked) | 5 |
| [The emulator steps over it](#stepped-over) | 8 |
| [Two sources disagree](#sources-disagree) | 3 |
| [Only with a switch](#only-with-a-switch) | 9 |
| [No meaning at all](#no-meaning-at-all), core | 73 |
| [No meaning at all](#no-meaning-at-all), further groups | 295 |
| **All** | **508** |

<!-- end generated: counts -->

**How to read the formulas.** Registers hold 32 bits. A result keeps its low 32 bits. Numbers are unsigned unless wrapped in `signed()`.

| In a formula | Meaning |
|---|---|
| `k`, `k1`, `k2` | A constant, with the sign the listing shows |
| `u32(k)` | The constant as a 32-bit pattern (-1 becomes `0xffffffff`) |
| `sext(x, 8)` | The low 8 bits of `x`, widened keeping the sign |
| `<<`, `>>` | Shift left, shift right |
| `&`, `^`, `~` | AND, exclusive OR, NOT. A single vertical bar is OR |
| `flag`, `carry`, `overflow` | The three one-bit results |
| `mem8[a]`, `mem16[a]`, `mem32[a]` | The memory at address `a`, little-endian |
| `special[n]` | [Special register](processors.md#registers-and-calling-convention) number `n` |
| `pc`, `next`, `target` | The next instruction to run, the one after this one, the address in the listing |
| `quotient(a, b)` | `a` divided by `b`, rounded toward zero |

"Uses in the Dell" counts the places in the Dell UP2718Q's program; a dash means none was found.

### Load constants and copy

<!-- begin generated: understood-constants -->

| Instruction | Bytes | What it does | Formula | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bt.movi rD,k</code> | 2 | Put a small constant into a register.<br>`k`: -16 to 15 | `rD = k` | 23,038 |
| <code style="white-space:pre">bt.movhi rD,k</code><br><code style="white-space:pre">bn.movhi rD,k</code><br><code style="white-space:pre">bg.movhi rD,k</code> | 2<br>3<br>4 | Put a constant into the upper half of a register. The lower bits become 0. An OR or an add then fills the lower half.<br>`k`: 0 to 31 (`bt`), 0 to 8,191 (`bn`), 0 to 65,535 (`bg`) | `rD = k << 16` | 1,727<br>1,331<br>14,151 |
| <code style="white-space:pre">bt.mov rD,rA</code> | 2 | Copy a register. | `rD = rA` | 17,336 |
| <code style="white-space:pre">bn.cmov rD,rA,rB</code> | 3 | Choose one of two registers by the flag. | `rD = rA if flag else rB` | 1,093 |
| <code style="white-space:pre">bn.cmovri rD,rA,k</code> | 3 | Choose a register or a constant by the flag.<br>`k`: -16 to 15 | `rD = rA if flag else k` | 299 |
| <code style="white-space:pre">bn.cmovir rD,k,rB</code> | 3 | Choose a constant or a register by the flag.<br>`k`: -16 to 15 | `rD = k if flag else rB` | 25 |
| <code style="white-space:pre">bn.cmovii rD,k1,k2</code> | 3 | Choose one of two constants by the flag.<br>`k1`: -16 to 15; `k2`: -16 to 15 | `rD = k1 if flag else k2` | 75 |

<!-- end generated: understood-constants -->

A full 32-bit constant takes two instructions, the upper half first.

### Arithmetic

<!-- begin generated: understood-arithmetic -->

| Instruction | Bytes | What it does | Formula | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bt.add rD,rA</code><br><code style="white-space:pre">bn.add rD,rA,rB</code> | 2<br>3 | Add two registers. Also sets the carry. The 2-byte form adds into its first register. | `carry = rA + rB > 0xffffffff`<br>`rD = rA + rB`<br>`bt` form:<br>`carry = rD + rA > 0xffffffff`<br>`rD = rD + rA` | 8,678<br>4,245 |
| <code style="white-space:pre">bt.addi rD,k</code><br><code style="white-space:pre">bn.addi rD,rA,k</code><br><code style="white-space:pre">bg.addi rD,rA,k</code> | 2<br>3<br>4 | Add a constant. Also sets the carry. The 2-byte form adds into its own register.<br>`k`: -16 to 15 (`bt`), -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `carry = rA + u32(k) > 0xffffffff`<br>`rD = rA + k`<br>`bt` form:<br>`carry = rD + u32(k) > 0xffffffff`<br>`rD = rD + k` | 6,663<br>6,091<br>7,918 |
| <code style="white-space:pre">bn.sub rD,rA,rB</code> | 3 | Subtract. The carry records a borrow. | `carry = rA < rB`<br>`rD = rA - rB` | 2,128 |
| <code style="white-space:pre">bn.addc rD,rA,rB</code> | 3 | Add with carry: the second half of a 64-bit addition. | `total = rA + rB + carry`<br>`rD = total`<br>`carry = total > 0xffffffff` | 120 |
| <code style="white-space:pre">bn.subb rD,rA,rB</code> | 3 | Subtract with borrow: the second half of a 64-bit subtraction. | `total = rA - rB - carry`<br>`rD = total`<br>`carry = total < 0` | 46 |
| <code style="white-space:pre">bg.addic rD,rA,k</code> | 4 | Add a constant and the carry. Also records a signed overflow. It is the only instruction that does.<br>`k`: -32,768 to 32,767 | `overflow = not fits_signed(signed(rA) + k + carry)`<br>`total = rA + u32(k) + carry`<br>`rD = total`<br>`carry = total > 0xffffffff` | 5 |

<!-- end generated: understood-arithmetic -->

### Logic and shifts

<!-- begin generated: understood-logic -->

| Instruction | Bytes | What it does | Formula | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bn.and rD,rA,rB</code> | 3 | Bitwise AND. | `rD = rA & rB` | 1,859 |
| <code style="white-space:pre">bn.andi rD,rA,k</code><br><code style="white-space:pre">bg.andi rD,rA,k</code> | 3<br>4 | Bitwise AND with a constant that is never negative. Keeps the chosen low bits.<br>`k`: 0 to 255 (`bn`), 0 to 65,535 (`bg`) | `rD = rA & k` | 3,454<br>– |
| <code style="white-space:pre">bn.or rD,rA,rB</code> | 3 | Bitwise OR. | <code>rD = rA &#124; rB</code> | 1,808 |
| <code style="white-space:pre">bn.ori rD,rA,k</code><br><code style="white-space:pre">bg.ori rD,rA,k</code> | 3<br>4 | Bitwise OR with a constant that is never negative.<br>`k`: 0 to 255 (`bn`), 0 to 65,535 (`bg`) | <code>rD = rA &#124; k</code> | 13,521<br>11,988 |
| <code style="white-space:pre">bn.xor rD,rA,rB</code> | 3 | Bitwise exclusive OR. | `rD = rA ^ rB` | 236 |
| <code style="white-space:pre">bn.xori rD,rA,k</code><br><code style="white-space:pre">bg.xori rD,rA,k</code> | 3<br>4 | Exclusive OR with a signed constant: a negative one flips the upper bits too.<br>`k`: -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `rD = rA ^ u32(k)` | –<br>– |
| <code style="white-space:pre">bn.nand rD,rA,rB</code> | 3 | Bitwise NOT AND. With the same register twice it flips every bit. | `rD = ~(rA & rB)` | 90 |
| <code style="white-space:pre">bn.sll rD,rA,rB</code> | 3 | Shift left. Only the low 5 bits of the second register count. | `rD = rA << (rB & 31)` | 551 |
| <code style="white-space:pre">bn.slli rD,rA,k</code> | 3 | Shift left by a constant.<br>`k`: 0 to 31 | `rD = rA << k` | 4,016 |
| <code style="white-space:pre">bn.srl rD,rA,rB</code> | 3 | Shift right, filling with zeros. | `rD = rA >> (rB & 31)` | 129 |
| <code style="white-space:pre">bn.srli rD,rA,k</code> | 3 | Shift right by a constant, filling with zeros.<br>`k`: 0 to 31 | `rD = rA >> k` | 2,290 |
| <code style="white-space:pre">bn.sra rD,rA,rB</code> | 3 | Shift right, keeping the sign. | `rD = signed(rA) >> (rB & 31)` | 119 |
| <code style="white-space:pre">bn.srai rD,rA,k</code> | 3 | Shift right by a constant, keeping the sign.<br>`k`: 0 to 31 | `rD = signed(rA) >> k` | 520 |
| <code style="white-space:pre">bn.ror rD,rA,rB</code> | 3 | Rotate right: bits that leave at the bottom come back at the top. | `rD = ror(rA, rB & 31)` | – |
| <code style="white-space:pre">bn.rori rD,rA,k</code> | 3 | Rotate right by a constant.<br>`k`: 0 to 31 | `rD = ror(rA, k)` | – |
| <code style="white-space:pre">bn.extbz rD,rA</code> | 3 | Keep the low byte and clear the rest. | `rD = rA & 0xff` | 2,243 |
| <code style="white-space:pre">bn.extbs rD,rA</code> | 3 | Take the low byte as a signed number. | `rD = sext(rA, 8)` | 187 |
| <code style="white-space:pre">bn.exthz rD,rA</code> | 3 | Keep the low 16 bits and clear the rest. | `rD = rA & 0xffff` | 2,428 |
| <code style="white-space:pre">bn.exths rD,rA</code> | 3 | Take the low 16 bits as a signed number. | `rD = sext(rA, 16)` | 280 |
| <code style="white-space:pre">bn.ff1 rD,rA</code> | 3 | Find the lowest bit that is 1. The lowest bit of all counts as 1. The result is 0 if no bit is set. | `rD = first_one(rA)` | 167 |
| <code style="white-space:pre">bn.clz rD,rA</code> | 3 | Count the zero bits above the highest 1. For 0 the result is -1, not 32. | `rD = leading_zeros(rA) if rA else -1` | – |

<!-- end generated: understood-logic -->

### Multiply and divide

<!-- begin generated: understood-muldiv -->

| Instruction | Bytes | What it does | Formula | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bn.mul rD,rA,rB</code> | 3 | Multiply. The register gets the low 32 bits. Special register 0x2808 gets the high 32 bits of the signed product. | `special[0x2808] = (signed(rA) * signed(rB)) >> 32`<br>`rD = rA * rB` | 4,716 |
| <code style="white-space:pre">bn.mulu rD,rA,rB</code> | 3 | The same, with the high 32 bits of the unsigned product. | `special[0x2808] = (rA * rB) >> 32`<br>`rD = rA * rB` | – |
| <code style="white-space:pre">bg.muli rD,rA,k</code> | 4 | Multiply by a signed constant. The high half is kept as for `bn.mul`; that part rests on little evidence.<br>`k`: -32,768 to 32,767 | `special[0x2808] = (signed(rA) * k) >> 32`<br>`rD = rA * k` | – |
| <code style="white-space:pre">bn.div rD,rA,rB</code> | 3 | Signed division, rounded toward zero. The most negative number divided by -1 stays the most negative number. | `rD = quotient(signed(rA), signed(rB))` | 251 |
| <code style="white-space:pre">bn.divu rD,rA,rB</code> | 3 | Unsigned division. | `rD = quotient(rA, rB)` | 483 |

<!-- end generated: understood-muldiv -->

### Compare

<!-- begin generated: understood-compare -->

| Instruction | Bytes | What it does | Formula | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bn.sfeq rA,rB</code> | 3 | Set the flag if the first register is equal to the second. | `flag = rA == rB` | 126 |
| <code style="white-space:pre">bn.sfeqi rA,k</code><br><code style="white-space:pre">bg.sfeqi rA,k</code> | 3<br>4 | Set the flag if the register is equal to the constant.<br>`k`: -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `flag = rA == u32(k)` | 1,095<br>859 |
| <code style="white-space:pre">bn.sfne rA,rB</code> | 3 | Set the flag if the first register is different from the second. | `flag = rA != rB` | 127 |
| <code style="white-space:pre">bn.sfnei rA,k</code><br><code style="white-space:pre">bg.sfnei rA,k</code> | 3<br>4 | Set the flag if the register is different from the constant.<br>`k`: -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `flag = rA != u32(k)` | 1,354<br>827 |
| <code style="white-space:pre">bn.sfgts rA,rB</code> | 3 | Set the flag if the first register is greater than, signed the second. | `flag = signed(rA) > signed(rB)` | 24 |
| <code style="white-space:pre">bn.sfgtsi rA,k</code><br><code style="white-space:pre">bg.sfgtsi rA,k</code> | 3<br>4 | Set the flag if the register is greater than, signed the constant.<br>`k`: -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `flag = signed(rA) > k` | 90<br>23 |
| <code style="white-space:pre">bn.sfgtu rA,rB</code> | 3 | Set the flag if the first register is greater than, unsigned the second. | `flag = rA > rB` | 173 |
| <code style="white-space:pre">bn.sfgtui rA,k</code><br><code style="white-space:pre">bg.sfgtui rA,k</code> | 3<br>4 | Set the flag if the register is greater than, unsigned the constant. The constant is widened with its sign first, then read as unsigned.<br>`k`: -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `flag = rA > u32(k)` | 289<br>389 |
| <code style="white-space:pre">bn.sfles rA,rB</code> | 3 | Set the flag if the first register is less than or equal to, signed the second. | `flag = signed(rA) <= signed(rB)` | 41 |
| <code style="white-space:pre">bn.sflesi rA,k</code><br><code style="white-space:pre">bg.sflesi rA,k</code> | 3<br>4 | Set the flag if the register is less than or equal to, signed the constant.<br>`k`: -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `flag = signed(rA) <= k` | 159<br>23 |
| <code style="white-space:pre">bn.sfleu rA,rB</code> | 3 | Set the flag if the first register is less than or equal to, unsigned the second. | `flag = rA <= rB` | 161 |
| <code style="white-space:pre">bn.sfleui rA,k</code><br><code style="white-space:pre">bg.sfleui rA,k</code> | 3<br>4 | Set the flag if the register is less than or equal to, unsigned the constant. The constant is widened with its sign first, then read as unsigned.<br>`k`: -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `flag = rA <= u32(k)` | 287<br>278 |
| <code style="white-space:pre">bt.sfgtsi_minus32769 rA</code> | 2 | Compare with the fixed number -32769 (signed). It has no constant of its own. | `flag = signed(rA) > -32769` | – |
| <code style="white-space:pre">bt.sflesi_minus32769 rA</code> | 2 | Compare with the fixed number -32769 (signed). It has no constant of its own. | `flag = signed(rA) <= -32769` | – |
| <code style="white-space:pre">bt.sfgtui_minus32769 rA</code> | 2 | Compare with the fixed number -32769 (unsigned). It has no constant of its own. | `flag = rA > u32(-32769)` | – |
| <code style="white-space:pre">bt.sfleui_minus32769 rA</code> | 2 | Compare with the fixed number -32769 (unsigned). It has no constant of its own. | `flag = rA <= u32(-32769)` | – |

<!-- end generated: understood-compare -->

### Branches, jumps and calls

<!-- begin generated: understood-branches -->

| Instruction | Bytes | What it does | Formula | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bn.bf target</code>&#160;† | 3 | Branch if the flag is set.<br>distance in bytes: -32,768 to 32,767 | `if flag: pc = target` | 3,168 |
| <code style="white-space:pre">bn.bnf target</code>&#160;† | 3 | Branch if the flag is clear.<br>distance in bytes: -32,768 to 32,767 | `if not flag: pc = target` | 1,659 |
| <code style="white-space:pre">bn.beqi rA,k,target</code>&#160;†<br><code style="white-space:pre">bg.beqi rA,k,target</code>&#160;† | 3<br>4 | Branch if the register equals the constant. The flag is not used or changed.<br>`k`: -4 to 3 (`bn`), -16 to 15 (`bg`); distance in bytes: -128 to 127 (`bn`), -4,096 to 4,095 (`bg`) | `if rA == u32(k): pc = target` | 4,143<br>4,536 |
| <code style="white-space:pre">bg.beq rA,rB,target</code>&#160;† | 4 | Branch if the first register equals the second. The flag is not used or changed.<br>distance in bytes: -4,096 to 4,095 | `if rA == rB: pc = target` | 590 |
| <code style="white-space:pre">bn.bnei rA,k,target</code>&#160;†<br><code style="white-space:pre">bg.bnei rA,k,target</code>&#160;† | 3<br>4 | Branch if the register differs from the constant. The flag is not used or changed.<br>`k`: -4 to 3 (`bn`), -16 to 15 (`bg`); distance in bytes: -128 to 127 (`bn`), -4,096 to 4,095 (`bg`) | `if rA != u32(k): pc = target` | 2,078<br>2,728 |
| <code style="white-space:pre">bg.bne rA,rB,target</code>&#160;† | 4 | Branch if the first register differs from the second. The flag is not used or changed.<br>distance in bytes: -4,096 to 4,095 | `if rA != rB: pc = target` | 569 |
| <code style="white-space:pre">bn.bgtsi rA,k,target</code>&#160;†<br><code style="white-space:pre">bg.bgtsi rA,k,target</code>&#160;† | 3<br>4 | Branch if the register is greater than (signed) the constant. The flag is not used or changed.<br>`k`: -4 to 3 (`bn`), -16 to 15 (`bg`); distance in bytes: -128 to 127 (`bn`), -4,096 to 4,095 (`bg`) | `if signed(rA) > k: pc = target` | 47<br>41 |
| <code style="white-space:pre">bg.bgts rA,rB,target</code>&#160;† | 4 | Branch if the first register is greater than (signed) the second. The flag is not used or changed.<br>distance in bytes: -4,096 to 4,095 | `if signed(rA) > signed(rB): pc = target` | 137 |
| <code style="white-space:pre">bn.bgtui rA,k,target</code>&#160;†<br><code style="white-space:pre">bg.bgtui rA,k,target</code>&#160;† | 3<br>4 | Branch if the register is greater than (unsigned) the constant. The flag is not used or changed.<br>`k`: -4 to 3 (`bn`), -16 to 15 (`bg`); distance in bytes: -128 to 127 (`bn`), -4,096 to 4,095 (`bg`) | `if rA > u32(k): pc = target` | 137<br>378 |
| <code style="white-space:pre">bg.bgtu rA,rB,target</code>&#160;† | 4 | Branch if the first register is greater than (unsigned) the second. The flag is not used or changed.<br>distance in bytes: -4,096 to 4,095 | `if rA > rB: pc = target` | 474 |
| <code style="white-space:pre">bn.blesi rA,k,target</code>&#160;†<br><code style="white-space:pre">bg.blesi rA,k,target</code>&#160;† | 3<br>4 | Branch if the register is at most (signed) the constant. The flag is not used or changed.<br>`k`: -4 to 3 (`bn`), -16 to 15 (`bg`); distance in bytes: -128 to 127 (`bn`), -4,096 to 4,095 (`bg`) | `if signed(rA) <= k: pc = target` | 224<br>193 |
| <code style="white-space:pre">bg.bles rA,rB,target</code>&#160;† | 4 | Branch if the first register is at most (signed) the second. The flag is not used or changed.<br>distance in bytes: -4,096 to 4,095 | `if signed(rA) <= signed(rB): pc = target` | 139 |
| <code style="white-space:pre">bn.bleui rA,k,target</code>&#160;†<br><code style="white-space:pre">bg.bleui rA,k,target</code>&#160;† | 3<br>4 | Branch if the register is at most (unsigned) the constant. The flag is not used or changed.<br>`k`: -4 to 3 (`bn`), -16 to 15 (`bg`); distance in bytes: -128 to 127 (`bn`), -4,096 to 4,095 (`bg`) | `if rA <= u32(k): pc = target` | 299<br>344 |
| <code style="white-space:pre">bg.bleu rA,rB,target</code>&#160;† | 4 | Branch if the first register is at most (unsigned) the second. The flag is not used or changed.<br>distance in bytes: -4,096 to 4,095 | `if rA <= rB: pc = target` | 562 |
| <code style="white-space:pre">bt.j target</code>&#160;†<br><code style="white-space:pre">bn.j target</code>&#160;†<br><code style="white-space:pre">bg.j target</code>&#160;† | 2<br>3<br>4 | Jump.<br>distance in bytes: -512 to 511 (`bt`), -131,072 to 131,071 (`bn`), -16,777,216 to 16,777,215 (`bg`) | `pc = target` | 5,429<br>4,338<br>1,554 |
| <code style="white-space:pre">bn.jal target</code>&#160;†<br><code style="white-space:pre">bg.jal target</code>&#160;† | 3<br>4 | Call: jump and keep the address of the next instruction in r9.<br>distance in bytes: -131,072 to 131,071 (`bn`), -16,777,216 to 16,777,215 (`bg`) | `r9 = next`<br>`pc = target` | 4<br>24,227 |
| <code style="white-space:pre">bt.jr rA</code>&#160;† | 2 | Jump to the address in a register. With r9 this returns from a function. | `pc = rA` | 4,200 |
| <code style="white-space:pre">bt.jalr rA</code>&#160;† | 2 | Call the function whose address is in a register. | `r9 = next`<br>`pc = rA` | 100 |

<!-- end generated: understood-branches -->

### Load and store

<!-- begin generated: understood-memory -->

| Instruction | Bytes | What it does | Formula | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bn.lbz rD,off(rA)</code><br><code style="white-space:pre">bg.lbz rD,off(rA)</code> | 3<br>4 | Load a byte. The upper bits become 0.<br>`off`: -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `rD = mem8[rA + off]` | 6,243<br>8,967 |
| <code style="white-space:pre">bn.lbs rD,off(rA)</code><br><code style="white-space:pre">bg.lbs rD,off(rA)</code> | 3<br>4 | Load a byte as a signed number.<br>`off`: -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `rD = sext(mem8[rA + off], 8)` | 123<br>10 |
| <code style="white-space:pre">bn.lhz rD,off(rA)</code><br><code style="white-space:pre">bg.lhz rD,off(rA)</code> | 3<br>4 | Load 16 bits. The upper bits become 0.<br>`off`: -128 to 126 in steps of 2 (`bn`), -32,768 to 32,766 in steps of 2 (`bg`) | `rD = mem16[rA + off]` | 3,776<br>934 |
| <code style="white-space:pre">bn.lhs rD,off(rA)</code><br><code style="white-space:pre">bg.lhs rD,off(rA)</code> | 3<br>4 | Load 16 bits as a signed number.<br>`off`: -128 to 126 in steps of 2 (`bn`), -32,768 to 32,766 in steps of 2 (`bg`) | `rD = sext(mem16[rA + off], 16)` | 340<br>19 |
| <code style="white-space:pre">bn.lwz rD,off(rA)</code><br><code style="white-space:pre">bg.lwz rD,off(rA)</code> | 3<br>4 | Load 32 bits.<br>`off`: -128 to 124 in steps of 4 (`bn`), -32,768 to 32,764 in steps of 4 (`bg`) | `rD = mem32[rA + off]` | 20,099<br>5,948 |
| <code style="white-space:pre">bn.sb off(rA),rB</code><br><code style="white-space:pre">bg.sb off(rA),rB</code> | 3<br>4 | Store the low byte of a register.<br>`off`: -128 to 127 (`bn`), -32,768 to 32,767 (`bg`) | `mem8[rA + off] = rB` | 6,147<br>3,225 |
| <code style="white-space:pre">bn.sh off(rA),rB</code><br><code style="white-space:pre">bg.sh off(rA),rB</code> | 3<br>4 | Store the low 16 bits of a register.<br>`off`: -128 to 126 in steps of 2 (`bn`), -32,768 to 32,766 in steps of 2 (`bg`) | `mem16[rA + off] = rB` | 3,875<br>760 |
| <code style="white-space:pre">bn.sw off(rA),rB</code><br><code style="white-space:pre">bg.sw off(rA),rB</code> | 3<br>4 | Store all 32 bits.<br>`off`: -128 to 124 in steps of 4 (`bn`), -32,768 to 32,764 in steps of 4 (`bg`) | `mem32[rA + off] = rB` | 14,592<br>1,819 |

<!-- end generated: understood-memory -->

### Stack and function entry

No special instruction for this is understood, and none is needed: the stock code moves the stack pointer `r1` with an add, and saves
registers with ordinary stores. A few forms whose names suggest function entry and return are under
[No meaning at all](#no-meaning-at-all).

### Special registers

What each number is: [Special registers](special-registers.md).

<!-- begin generated: understood-special -->

| Instruction | Bytes | What it does | Formula | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bg.mfspr rD,rA,k</code>&#160;† | 4 | Read a special register. Its number is rA + k. Here r0 counts as 0.<br>`k`: 0 to 4,095 | `rD = special[rA + k]` | 11 |
| <code style="white-space:pre">bg.mtspr rA,rB,k</code>&#160;† | 4 | Write a special register. Here r0 counts as 0. Writing number 0x11 also sets the flag and the carry.<br>`k`: 0 to 4,095 | `special[rA + k] = rB` | 15 |

<!-- end generated: understood-special -->

### Other

<!-- begin generated: understood-other -->

| Instruction | Bytes | What it does | Formula | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bt.nop k</code>&#160;† | 2 | Do nothing. The constant has no effect.<br>`k`: -8 to 7 | (nothing) | 2 |

<!-- end generated: understood-other -->

## Not understood

Nothing below is established. Where a column says what a name suggests, it is a **guess** from the letters of the name. Operand names
such as `rD` are the labels of the instruction table; they do not show which way data goes.

### Acted on but not checked

The emulator does something for these. Neither the firmware run nor a comparison in the project's data backs it.

<!-- begin generated: model -->

| Instruction | Bytes | What the emulator does | The name suggests (a guess) | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bt.rfe</code> | 2 | jumps to the saved address and restores the saved status register | return from an exception or interrupt | – |
| <code style="white-space:pre">bt.ei</code> | 2 | sets two bits of the status register that let interrupts through (taken from the vendor's simulator) | enable interrupts | – |
| <code style="white-space:pre">bt.di</code> | 2 | clears the same two bits (taken from the vendor's simulator) | disable interrupts | – |
| <code style="white-space:pre">bg.mfspr1 rD,k</code> | 4 | reads the special register with a constant number | move from special register | – |
| <code style="white-space:pre">bn.nop k</code> | 3 | nothing; `bn.nop 0` is also used as padding | no operation | – |

<!-- end generated: model -->

### Stepped over

The emulator has no cache and no write buffer, so these have no effect there. The Dell's program contains some of them. What they do on
the chip was not tested.

<!-- begin generated: nothing -->

| Instruction | Bytes | The name suggests (a guess) | Uses in the Dell |
| --- | --- | --- | --- |
| <code style="white-space:pre">bg.prefetch off(rA)</code> | 4 | fetch into the cache ahead of use | – |
| <code style="white-space:pre">bg.flush off(rA)</code> | 4 | write cached data back to memory | – |
| <code style="white-space:pre">bg.invalidate off(rA)</code> | 4 | throw cached data away | – |
| <code style="white-space:pre">bg.flush_invalidate off(rA)</code> | 4 | write back, then throw away | – |
| <code style="white-space:pre">bg.flush_line off(rA),k</code> | 4 | write one cache line back | 4 |
| <code style="white-space:pre">bg.invalidate_line off(rA),k</code> | 4 | throw one cache line away | 4 |
| <code style="white-space:pre">bg.flush_invalidate_line off(rA),k</code> | 4 | write back and throw away one cache line | – |
| <code style="white-space:pre">bg.syncwritebuffer</code> | 4 | wait until pending writes have reached memory | 5 |

<!-- end generated: nothing -->

### Sources disagree

<!-- begin generated: disagree -->

| Instruction | Bytes | What it is meant to do | Where they differ | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bg.bf target</code> | 4 | Branch if the flag is set, 4-byte form. | The vendor's table gives the offset 23 bits; the public Ghidra module read 13. Both give the same target within 4,096 bytes. The emulator uses 23 bits. | – |
| <code style="white-space:pre">bg.bnf target</code> | 4 | Branch if the flag is clear, 4-byte form (the vendor's name). | The vendor's table says it tests the flag. The older reading (Ghidra module, former Python emulator) compared two registers: branch if rD == rA. The emulator follows the vendor unless switched. | – |
| <code style="white-space:pre">bg.mtspr1 rB,k</code> | 4 | Write the special register with a constant number. | The emulator writes the special register. An older emulator stored the value to memory at that address. | – |

<!-- end generated: disagree -->

### Only with a switch

The emulator refuses these unless its `ext_insn` switch is on. Each meaning was taken from runs in the vendor's simulator. The
project's data holds such cases for `bn.fl1` only, and no firmware needs any of these.

<!-- begin generated: switch -->

| Instruction | Bytes | What the emulator does with the switch on | The name suggests (a guess) | Uses in the Dell |
| --- | --- | --- | --- | --- |
| <code style="white-space:pre">bn.fl1 rD,rA</code> | 3 | rD = the place of the highest 1 bit of rA, counted from 1; 0 if rA is 0 | find the last 1 | – |
| <code style="white-space:pre">bt.push rA</code> | 2 | lowers r1 by 4 and stores the register there (the direction is inferred) | push onto the stack | – |
| <code style="white-space:pre">bt.pop rD</code> | 2 | loads the register from the address in r1 and raises r1 by 4 (the direction is inferred) | take from the stack | – |
| <code style="white-space:pre">bn.msw off(rA),rB,k</code> | 3 | stores k + 2 registers, from rB upward, as 32-bit words from rA + off | store several words | – |
| <code style="white-space:pre">bn.mlwz rD,off(rA),k</code> | 3 | loads k + 2 words from rA + off into the registers from rD upward | load several words | – |
| <code style="white-space:pre">bg.divl rD,rA,rB,k</code> | 4 | rD = (rA shifted left by k) / rB, signed; the high part goes to special register 0x2808 | long division | – |
| <code style="white-space:pre">bg.divlr rD,rA,rB,k</code> | 4 | as `bg.divl`, after adding half the divisor, to round | long division, rounded | – |
| <code style="white-space:pre">bg.divlu rD,rA,rB,k</code> | 4 | as `bg.divl`, unsigned | long division, unsigned | – |
| <code style="white-space:pre">bg.divlru rD,rA,rB,k</code> | 4 | as `bg.divlr`, unsigned | long division, unsigned and rounded | – |

<!-- end generated: switch -->

### No meaning at all

The name, the length and the operands are known. The emulator stops at them with `unknown instruction`. Whether the chip has them is not
known, unless the Dell's program uses them.

<!-- begin generated: guess -->

| Instruction | Bytes | The name suggests (a guess) | Uses in the Dell |
| --- | --- | --- | --- |
| <code style="white-space:pre">bt.trap k</code> | 2 | raise an exception on purpose | – |
| <code style="white-space:pre">bt.stack rD,k1,k2</code> | 2 | something about the stack frame | – |
| <code style="white-space:pre">bt.sys</code> | 2 | system call | – |
| <code style="white-space:pre">bt.wait</code> | 2 | wait for an interrupt | – |
| <code style="white-space:pre">bt.synci</code> | 2 | synchronise instructions | – |
| <code style="white-space:pre">bt.syncd</code> | 2 | synchronise data | – |
| <code style="white-space:pre">bt.syncp</code> | 2 | synchronise the processor | – |
| <code style="white-space:pre">bt.return</code> | 2 | return from a function | – |
| <code style="white-space:pre">bt.add16 rD</code> | 2 | something about adding with 16 | – |
| <code style="white-space:pre">bt.mov16 rD</code> | 2 | something about moving with 16 | – |
| <code style="white-space:pre">bt.dm</code> | 2 | no guess | – |
| <code style="white-space:pre">bt.em</code> | 2 | no guess | – |
| <code style="white-space:pre">bn.pclwz off(rA)</code> | 3 | load a word from near the current address | – |
| <code style="white-space:pre">bg.pclwz off(rA)</code> | 4 | load a word from near the current address | – |
| <code style="white-space:pre">bn.flb rD,rA,rB</code> | 3 | find the last 1 or the leading bit | – |
| <code style="white-space:pre">bn.andn rD,rA,rB</code> | 3 | AND with the second value inverted | – |
| <code style="white-space:pre">bn.cnreti k1,k2</code> | 3 | return from a function, conditional or compressed | – |
| <code style="white-space:pre">bn.creti k1,k2</code> | 3 | return from a function, conditional | – |
| <code style="white-space:pre">bn.exp rD,rA</code> | 3 | count redundant sign bits, or an exponent | – |
| <code style="white-space:pre">bn.exp16 rD,rA</code> | 3 | the same on 16 bits | – |
| <code style="white-space:pre">bn.sgn rD,rA</code> | 3 | sign of a number (-1, 0 or 1) | – |
| <code style="white-space:pre">bn.sgnz1 rD,rA</code> | 3 | sign, with zero counted as 1 | – |
| <code style="white-space:pre">bn.sgnz_1 rD,rA</code> | 3 | sign, with zero counted as -1 | – |
| <code style="white-space:pre">bn.sgnp rD,rA</code> | 3 | sign, for a pair | – |
| <code style="white-space:pre">bn.sgnpz1 rD,rA</code> | 3 | sign of a pair, zero as 1 | – |
| <code style="white-space:pre">bn.sgnpz_1 rD,rA</code> | 3 | sign of a pair, zero as -1 | – |
| <code style="white-space:pre">bn.entri k1,k2</code> | 3 | enter a function: make room on the stack | – |
| <code style="white-space:pre">bn.reti k1,k2</code> | 3 | release the stack and return | – |
| <code style="white-space:pre">bn.rtnei k1,k2</code> | 3 | release the stack and return | – |
| <code style="white-space:pre">bn.srlri rD,rA,k</code> | 3 | shift right and round, unsigned | – |
| <code style="white-space:pre">bn.srari rD,rA,k</code> | 3 | shift right and round, signed | – |
| <code style="white-space:pre">bn.srarzi rD,rA,k</code> | 3 | shift right and round toward zero | – |
| <code style="white-space:pre">bn.bsl rD,rA,rB</code> | 3 | bit-field select or shift | – |
| <code style="white-space:pre">bg.dma_op rA,rB</code> | 4 | start or control a memory copy engine | – |
| <code style="white-space:pre">bg.getpcofs rD,k</code> | 4 | get an address relative to the current one | – |
| <code style="white-space:pre">bg.addpcofs rD,k</code> | 4 | add to the current address | – |
| <code style="white-space:pre">bg.chk_lu rC,off(rA),rB</code> | 4 | bounds check | – |
| <code style="white-space:pre">bg.chk_ll rC,off(rA),rB</code> | 4 | bounds check | – |
| <code style="white-space:pre">bg.ldww rD,off(rA),qd,k</code> | 4 | load two words | – |
| <code style="white-space:pre">bg.ldwwx rD,off(rA),qd,k</code> | 4 | load two words, another addressing | – |
| <code style="white-space:pre">bg.ldww2 rD,off(rA),qd,k</code> | 4 | load two words | – |
| <code style="white-space:pre">bg.ldww2x rD,off(rA),qd,k</code> | 4 | load two words, another addressing | – |
| <code style="white-space:pre">bg.dummy1 rD,ac,k,rA</code> | 4 | no guess | – |
| <code style="white-space:pre">bg.dummy3 ac,rA,rB,qd</code> | 4 | no guess | – |
| <code style="white-space:pre">bg.btb k1,k2,target</code> | 4 | something about the branch target buffer | – |
| <code style="white-space:pre">bg.loop target</code> | 4 | hardware loop | – |
| <code style="white-space:pre">bg.loopi target</code> | 4 | hardware loop with a constant count | – |
| <code style="white-space:pre">bg.lhq qd,k</code> | 4 | load several 16-bit values | – |
| <code style="white-space:pre">bg.lhqq k1,k2</code> | 4 | load several 16-bit values | – |
| <code style="white-space:pre">bg.ext rD,rA,k,rB</code> | 4 | extract a bit field, signed | – |
| <code style="white-space:pre">bg.extu rD,rA,k,rB</code> | 4 | extract a bit field, unsigned | – |
| <code style="white-space:pre">bg.exti rD,rA,k1,k2</code> | 4 | extract a bit field, position given as a constant | – |
| <code style="white-space:pre">bg.extui rD,rA,k1,k2</code> | 4 | the same, unsigned | – |
| <code style="white-space:pre">bg.extr rD,rA,rC,rB</code> | 4 | extract, another form | – |
| <code style="white-space:pre">bg.extru rD,rA,rC,rB</code> | 4 | extract, another form, unsigned | – |
| <code style="white-space:pre">bg.extri rD,rA,rC,k</code> | 4 | extract, another form, constant | – |
| <code style="white-space:pre">bg.extrui rD,rA,rC,k</code> | 4 | the same, unsigned | – |
| <code style="white-space:pre">bg.dep rD,rA,k,rB</code> | 4 | put a bit field into a register | – |
| <code style="white-space:pre">bg.depi rD,rA,k1,k2</code> | 4 | the same with a constant | – |
| <code style="white-space:pre">bg.depr rD,rA,rC,rB</code> | 4 | deposit, another form | – |
| <code style="white-space:pre">bg.depri rD,rA,rC,k</code> | 4 | deposit, another form, constant | – |
| <code style="white-space:pre">bg.minui rD,rA,k</code> | 4 | smaller of two, unsigned constant | – |
| <code style="white-space:pre">bg.maxi rD,rA,k</code> | 4 | larger of two, constant | – |
| <code style="white-space:pre">bg.mini rD,rA,k</code> | 4 | smaller of two, constant | – |
| <code style="white-space:pre">bg.maxui rD,rA,k</code> | 4 | larger of two, unsigned constant | – |
| <code style="white-space:pre">bg.minu rD,rA,rB</code> | 4 | smaller of two, unsigned | – |
| <code style="white-space:pre">bg.max rD,rA,rB</code> | 4 | larger of two | – |
| <code style="white-space:pre">bg.min rD,rA,rB</code> | 4 | smaller of two | – |
| <code style="white-space:pre">bg.maxu rD,rA,rB</code> | 4 | larger of two, unsigned | – |
| <code style="white-space:pre">bg.fft k1,rA,rB,k2</code> | 4 | a step of a Fourier transform | – |
| <code style="white-space:pre">bg.fftr k1,rA,rB,k2</code> | 4 | a step of a Fourier transform, another form | – |
| <code style="white-space:pre">bg.ifft k1,rA,rB,k2</code> | 4 | a step of the inverse transform | – |
| <code style="white-space:pre">bg.ifftr k1,rA,rB,k2</code> | 4 | a step of the inverse transform, another form | – |

<!-- end generated: guess -->

<!-- begin generated: groups -->

### Vector (69)

The names suggest (a guess): work on several small numbers at once, in separate registers v0 and up: `add`, `sub`, `avg` (average), `min`, `max`, shifts, compares, `ld`/`sd` (load, store).

| Bytes | Operands | Instructions |
| --- | --- | --- |
| 4 | `v,v,v` | `mv.add`, `mv.addu`, `mv.add.b`, `mv.addu.b`, `mv.sad.b`, `mv.sub`, `mv.subu`, `mv.sub.b`, `mv.subu.b`, `mv.avg`, `mv.avgu`, `mv.avg.b`, `mv.avgu.b`, `mv.avg0`, `mv.avg0u`, `mv.avg0.b`, `mv.avg0u.b`, `mv.saddl`, `mv.saddh`, `mv.mulu.b`, `mv.sra`, `mv.srl`, `mv.sll`, `mv.and`, `mv.or`, `mv.xor`, `mv.seq`, `mv.seq.b`, `mv.slt`, `mv.sltu`, `mv.slt.b`, `mv.sltu.b`, `mv.min`, `mv.minu`, `mv.max`, `mv.maxu` |
| 4 | `v,v` | `mv.abs`, `mv.textnz`, `mv.lzc`, `mv.rand`, `mv.ror`, `mv.upckl`, `mv.upckh` |
| 4 | `v,v,k` | `mv.dup`, `mv.rnd`, `mv.rndu`, `mv.rnd.b`, `mv.rndu.b` |
| 4 | `v,v,v,v` | `mv.clip3u`, `mv.clip3`, `mv.pckx`, `mv.sacc`, `mv.opm` |
| 4 | `r,v,k` | `mv.mfv`, `mv.mfvu`, `mv.mfv.b`, `mv.mfvu.b` |
| 4 | `k(r),v` | `mv.sdv`, `mv.sdw` |
| 4 | `r,v` | `mv.mfvw`, `mv.mmk` |
| 4 | `v,k(r)` | `mv.ldv`, `mv.ldw` |
| 4 | `v,r,k` | `mv.mtv`, `mv.mtvw` |
| 4 | `v,v,v,v,k,k` | `mv.opt`, `mv.opc` |
| 4 | `v,v,v,k` | `mv.cat` |
| 4 | `v,v,v,v,k` | `mv.opv` |

### Multiply and accumulate (154)

The names suggest (a guess): multiply and add up into wide totals: `mul`, `mac` (add the product), `msb` (subtract it), with `ll`, `hl` and so on for which halves are used.

| Bytes | Operands | Instructions |
| --- | --- | --- |
| 4 | `accumulator,r,queue` | `bg.amulq`, `bg.amacq`, `bg.amsbq`, `bg.amul16q`, `bg.amul16cq`, `bg.amul16cnq`, `bg.amac16q`, `bg.amac16cq`, `bg.amac16cnq`, `bg.amsb16q`, `bg.amsb16cq`, `bg.amsb16cnq`, `bg.amulqu`, `bg.amacqu`, `bg.amsbqu`, `bg.amulq_wl`, `bg.amacq_wl`, `bg.amsbq_wl`, `bg.amulq_ll`, `bg.amacq_ll`, `bg.amsbq_ll`, `bg.amulq_hl`, `bg.amacq_hl`, `bg.amsbq_hl`, `bg.amulq_wh`, `bg.amacq_wh`, `bg.amsbq_wh`, `bg.amulq_lh`, `bg.amacq_lh`, `bg.amsbq_lh`, `bg.amulq_hh`, `bg.amacq_hh`, `bg.amsbq_hh` |
| 4 | `accumulator,r,r` | `bg.amul`, `bg.amul16c`, `bg.amul16cn`, `bg.amac`, `bg.amac16c`, `bg.amac16cn`, `bg.amsb`, `bg.amsb16c`, `bg.amsb16cn`, `bg.amacw`, `bg.amulu`, `bg.amacu`, `bg.amsbu`, `bg.amul_wl`, `bg.amac_wl`, `bg.amsb_wl`, `bg.amul_ll`, `bg.amac_ll`, `bg.amsb_ll`, `bg.amul_hl`, `bg.amac_hl`, `bg.amsb_hl`, `bg.amul_wh`, `bg.amac_wh`, `bg.amsb_wh`, `bg.amul_lh`, `bg.amac_lh`, `bg.amsb_lh`, `bg.amul_hh`, `bg.amac_hh`, `bg.amsb_hh` |
| 4 | `accumulator` | `bg.amulqq`, `bg.amul16qq`, `bg.amul16cqq`, `bg.amul16cnqq`, `bg.amacqq`, `bg.amac16qq`, `bg.amac16cqq`, `bg.amac16cnqq`, `bg.amsbqq`, `bg.amsb16qq`, `bg.amsb16cqq`, `bg.amsb16cnqq` |
| 4 | `accumulator,k,k` | `bg.amul_lwqq`, `bg.amul16_lhqq`, `bg.amul16c_lwqq`, `bg.amul16cn_lwqq`, `bg.amac_lwqq`, `bg.amac16_lhqq`, `bg.amac16c_lwqq`, `bg.amac16cn_lwqq`, `bg.amsb_lwqq`, `bg.amsb16_lhqq`, `bg.amsb16c_lwqq`, `bg.amsb16cn_lwqq` |
| 4 | `accumulator,queue` | `bg.amuldq`, `bg.amul16dq`, `bg.amul16cdq`, `bg.amul16cndq`, `bg.amacdq`, `bg.amac16dq`, `bg.amac16cdq`, `bg.amac16cndq`, `bg.amsbdq`, `bg.amsb16dq`, `bg.amsb16cdq`, `bg.amsb16cndq` |
| 4 | `accumulator,queue,k` | `bg.amul_lwdq`, `bg.amul16_lhdq`, `bg.amul16c_lwdq`, `bg.amul16cn_lwdq`, `bg.amac_lwdq`, `bg.amac16_lhdq`, `bg.amac16c_lwdq`, `bg.amac16cn_lwdq`, `bg.amsb_lwdq`, `bg.amsb16_lhdq`, `bg.amsb16c_lwdq`, `bg.amsb16cn_lwdq` |
| 4 | `accumulator,r,queue,k` | `bg.amul_lwq`, `bg.amul16_lhq`, `bg.amul16c_lwq`, `bg.amul16cn_lwq`, `bg.amac_lwq`, `bg.amac16_lhq`, `bg.amac16c_lwq`, `bg.amac16cn_lwq`, `bg.amsb_lwq`, `bg.amsb16_lhq`, `bg.amsb16c_lwq`, `bg.amsb16cn_lwq` |
| 4 | `queue,r,r` | `bg.amacwqaddr_length`, `bg.amacwq2`, `bg.amacwq2addr`, `bg.pamacwqaddr_length`, `bg.pamacwq2`, `bg.pamacwq2addr` |
| 4 | `r,accumulator,k` | `bg.amacr40_32`, `bg.amacr40_32r`, `bg.amacr40_16`, `bg.amacr40_16r`, `bg.amacrc40_16`, `bg.amacrc40_16r` |
| 4 | `r,accumulator,r` | `bg.amacr40r_32`, `bg.amacr40r_32r`, `bg.amacr40r_16`, `bg.amacr40r_16r`, `bg.amacrc40r_16`, `bg.amacrc40r_16r` |
| 4 | `queue,r` | `bg.amacwq`, `bg.amacwqaddr`, `bg.pamacwq`, `bg.pamacwqaddr` |
| 4 | `accumulator,accumulator,accumulator` | `bg.amadd`, `bg.amsub` |
| 4 | `r,queue` | `bg.amacrq`, `bg.pamacrq` |
| 4 | `k,k,k,k,k` | `bg.pamac` |
| 4 | `r,accumulator,k,k` | `bg.amacr` |
| 4 | `r,accumulator,k,k,k,k` | `bg.amacr_ex` |
| 4 | `r,accumulator,k,r,k,k` | `bg.amacr_exr` |

### Signal processing (36)

The names suggest (a guess): arithmetic for signal processing: `_s` for results that stick at the limit, `sat` (limit), `crc`, complex numbers, bit reversal.

| Bytes | Operands | Instructions |
| --- | --- | --- |
| 3 | `r,r,r` | `bn.sub_s`, `bn.add_s`, `bn.dsl`, `bn.dsr`, `bn.bsa`, `bn.bsa_s`, `bn.crc_le`, `bn.pack_s`, `bn.muladdh`, `bn.muladdhx`, `bn.mulsubh`, `bn.mulsubhx`, `bn.addp_s`, `bn.subp_s`, `bn.addcn_s`, `bn.subcn_s` |
| 3 | `r,r,k` | `bn.dsli`, `bn.dsri`, `bn.sat`, `bn.satu`, `bn.satsu`, `bn.satus` |
| 3 | `r` | `bn.addcqq_s`, `bn.subcqq_s`, `bn.addcnqq_s`, `bn.subcnqq_s` |
| 3 | `r,r` | `bn.swab`, `bn.bitrev`, `bn.count1`, `bn.conjc` |
| 4 | `r,r` | `bg.abs`, `bg.absc` |
| 4 | `r,r,k,k` | `bg.satdepi`, `bg.satdepui` |
| 4 | `r,r,k,r` | `bg.satdep`, `bg.satdepu` |

### Floating point (26)

The names suggest (a guess): floating-point arithmetic and conversions: `sf` for 32-bit numbers, `df` for 64-bit ones. No firmware read uses floating point.

| Bytes | Operands | Instructions |
| --- | --- | --- |
| 3 | `r,r` | `bn.sf2df`, `bn.df2sf`, `bn.i2sf`, `bn.sf2i`, `bn.sfeqsf`, `bn.sflesf`, `bn.sfeqdf`, `bn.sfledf`, `bn.sfnesf`, `bn.sfgtsf`, `bn.sfnedf`, `bn.sfgtdf` |
| 3 | `r,r,r` | `bn.addsf`, `bn.subsf`, `bn.mulsf`, `bn.maddsf`, `bn.divsf`, `bn.remsf` |
| 4 | `r,r,r` | `bn.adddf`, `bn.subdf`, `bn.muldf`, `bn.madddf`, `bn.divdf`, `bn.remdf` |
| 4 | `r,r` | `bn.i2df`, `bn.df2i` |

### Quad-word load (10)

The names suggest (a guess): add or subtract with several loads in one instruction.

| Bytes | Operands | Instructions |
| --- | --- | --- |
| 3 | `r,k,k` | `bn.addc_s_lwqq`, `bn.subc_s_lwqq`, `bn.addcn_s_lwqq`, `bn.subcn_s_lwqq` |
| 3 | `r,r,queue,k` | `bn.addc_s_lwq`, `bn.subc_s_lwq`, `bn.addcn_s_lwq`, `bn.subcn_s_lwq` |
| 4 | `k,k` | `bg.lwqq` |
| 4 | `queue,k` | `bg.lwq` |

<!-- end generated: groups -->

To find an instruction, use the browser's Find (Ctrl+F, on a Mac Cmd+F): every name is written out in full.

## Where this comes from

Names, operands and limits come from the [instruction table](../how/reading.md#where-the-instruction-table-comes-from) in
`compiler/isa/isa_facts.json`, evidence from `emulator-rs/data/isa/aeon_r2_confidence.json`, and the meanings from
`scripts/instruction_meanings.toml`. The tables are written by:

```sh
poetry run python scripts/gen_instruction_reference.py
```

A test runs every formula under [Understood](#understood) against the emulator: `tests/test_instruction_formulas.py`.
