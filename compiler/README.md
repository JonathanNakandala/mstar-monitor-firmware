# C compiler for AEON R2

Patches and a back end that add the monitors' main processor to LLVM 23.1.7: `clang`, `ld.lld`, `llvm-objdump` and the other tools.
**[How to build it](../docs/setup.md#the-aeon-compiler) and [how to use it](../docs/tools/compiler.md).** You need no firmware for either.

| Folder | What it is |
|---|---|
| `llvm_build.py` | Checks the LLVM source, applies the patches, builds, and says whether a build is up to date |
| `patches/` | The five changes to LLVM's own files |
| `Aeon/` | The back end: turns LLVM's intermediate code into AEON instructions |
| `Clang/` | The target's options and argument passing in clang |
| [`aeon-llvm/`](aeon-llvm/README.md) | Assembler, disassembler, and the generator of the instruction tables |
| `isa/` | The instruction forms and relocation types, as data |
| `confidence/` | Which instructions were seen where, and how sure each is |
| [`targets/`](targets/README.md) | One file per processor, chip and board |
| `runtime/` | The support routines that compiled code calls: 64-bit and floating point arithmetic, memory copies |
| [`cc/`](cc/README.md) | `aeon-cc`, for whole programs that run in the emulator |
| [`patchkit/`](patchkit/README.md) | Puts your C into the Dell UP2718Q's program and tests it in the emulator. Needs your own dump |
| `flashfit.py` | Re-encodes a changed program so that few flash blocks differ. Needs your own dump |
| [`torture/`](torture/README.md) | Runs GCC's test programs, which it fetches |
| `tests/` | Tests of the compiler, the assembler, the linker and the runtime |

```sh
poetry run python compiler/llvm_build.py status     # is the build up to date?
poetry run pytest compiler                          # tests; those that miss a tool or a firmware file are skipped and say why
```

The changes to LLVM (`patches/`, `Aeon/`, `Clang/`, `aeon-llvm/`) are under the Apache licence 2.0 with
[LLVM exceptions](../LICENSES/LLVM-exception.txt), as LLVM itself. The instruction names and encodings come from
[another project](../THIRD_PARTY_NOTICES.md) under the MIT licence.
