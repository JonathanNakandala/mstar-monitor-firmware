# The assembler, the disassembler and the instruction tables

LLVM's back end for AEON R2 has two halves. This folder is the lower one: registers, instruction encodings, assembler, disassembler and
object files. Turning C into instructions is in `../Aeon/`.

| Part | What it is |
|---|---|
| `src/` | Assembler, printer, encoder, disassembler, and the policy that refuses unconfirmed instructions |
| `td/Aeon.td` | Registers and operand types, written by hand |
| `gen_td.py`, `td_*.py` | Write everything about single instructions, from `../isa/isa_facts.json`, `../isa/reloc_types.json`, `../targets/` and `emulator-rs/data/isa/aeon_r2_confidence.json` |

The names and encodings are those of the opcode table in the vendor's disassembler, taken from a public plugin for Binary Ninja,
[aeon-r2-architecture](https://github.com/xusheng6/aeon-r2-architecture) ([MIT](../../THIRD_PARTY_NOTICES.md)). Of the 508 forms, 108 were seen in a
firmware file. The relocation numbers, the short names (`b.`, `l.`) and
the byte orders were measured on the output of the vendor's assembler and linker.

The generated files go to `toolchain-work/aeon-llvm-gen/`. `../llvm_build.py configure` and `build` write them.

## Bytes and bits

* Instructions are 2, 3 or 4 bytes long, at any address. The first byte tells the length. No byte stands for two lengths, and 18 bytes
  start no instruction.
* Inside an instruction the most significant byte comes first: `bn.addi r3,r4,5` is `1c 64 05`, the 24-bit word `0x1c6405`. Bit 0 is the
  least significant bit of that word, in the facts file and in TableGen. So the tables can be copied over as they are.
* **Data is little endian.** The monitors mix the two: in the Dell's program, addresses of functions stand in memory least significant
  byte first.

`llvm-mc -aeon-byte-order` chooses: `el-ebinst` (default, as in the monitors), `eb` (everything most significant byte first) or `el`
(instructions reversed too).

| Concern | Where |
|---|---|
| Byte order of an instruction | `AeonMCCodeEmitter::encodeInstruction` writes the bytes itself and does not ask for LLVM's byte order |
| Length when decoding | `AeonGenLength.inc`, 256 entries, picks one of three decoder tables |
| Relocations | The type gives the field; the offset is the first byte the field touches, not the start of the instruction. Table: `../patches/0002-lld-aeon.patch` |
| Constants | Checked as 32-bit values: `0xfffffff0` is -16 where a signed 5-bit number is wanted, but `0xffff` does not fit a signed 16-bit one |

## Which instructions are accepted

`src/AeonPolicy.cpp`, when a program is assembled or compiled. The tiers and the lists are described in
[the board data](../targets/README.md#which-instructions-a-board-may-use).

| Option of `llvm-mc` and `llc` | Effect |
|---|---|
| `-aeon-board=ID` | Required, except to disassemble |
| `-aeon-allow-unconfirmed=T1`, `T2` or `T3` | Accept instructions up to this tier. T4 is never accepted |
| `-aeon-allow-banned=NAME` | Accept one instruction that is banned because two sources disagree about it |
| `-aeon-gate=-mNAME` | Accept a group that the vendor's assembler puts behind an option |
| `-aeon-confidence-report=FILE` | List the unconfirmed instructions that were accepted |

For `clang` the second one is `-maeon-allow-unconfirmed=`, the others need `-mllvm` before them.
