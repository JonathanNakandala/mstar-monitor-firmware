# Third-party notices

Work by others that is in this repository, changed or as it was, with the notice each licence asks to keep. The licence of the
project's own files is in [README.md](README.md#licence). Packages that Cargo, Poetry or the build scripts fetch, and
programs you install yourself, such as the SDCC compiler for `pm8051/`, are not copied here and keep their own licences.

| Work | Where it is used here | Licence |
|---|---|---|
| [aeon-r2-architecture](https://github.com/xusheng6/aeon-r2-architecture), a Binary Ninja plugin | Instruction table: `emulator-rs/crates/emu-aeon-decode/src/tables/`; in `compiler/`, `isa/isa_facts.json` and what is generated from it | MIT |
| [zlib](https://zlib.net) 1.3.1, altered | The compressor that gives the same bytes as the stock one: `emulator-rs/crates/mstar-gzip133/`; `_pygzip133.py` and `gzip133_trees.py` in `mstarfw/src/mstarfw/codecs/` | zlib |
| [LLVM](https://llvm.org) 23.1.7 | `compiler/patches/`, `compiler/Aeon/`, `compiler/Clang/`, `compiler/aeon-llvm/` | Apache 2.0 with LLVM exceptions |
| [Roboto](https://github.com/google/fonts/tree/main/ofl/roboto), a font, altered | 48 letters as dots, for two pictures of the documentation: `scripts/roboto_letters.bdf` | SIL Open Font License 1.1 |

## aeon-r2-architecture

Names, bit patterns and operands of 508 instruction forms are taken from its file `vendor_forms.json`. That project read them out of the
chip vendor's disassembler, a build of GNU `objdump`. Changed here: another notation for the operands, their scale and sign, and marks
for bits that the vendor's disassembler ignores.

```text
MIT License

Copyright (c) 2026 Xusheng Li

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## zlib

Parts of zlib's `deflate.c`, `deflate.h` and `trees.c`, rewritten in Rust and in Python, cut down to one job and changed to give the
bytes that the stock compressor (GNU gzip 1.3.3) gives. This is altered source, not the original software. It contains no code of
gzip. The files list what was changed.

```text
Copyright (C) 1995-2024 Jean-loup Gailly and Mark Adler

This software is provided 'as-is', without any express or implied
warranty.  In no event will the authors be held liable for any damages
arising from the use of this software.

Permission is granted to anyone to use this software for any purpose,
including commercial applications, and to alter it and redistribute it
freely, subject to the following restrictions:

1. The origin of this software must not be misrepresented; you must not
   claim that you wrote the original software. If you use this software
   in a product, an acknowledgment in the product documentation would be
   appreciated but is not required.
2. Altered source versions must be plainly marked as such, and must not be
   misrepresented as being the original software.
3. This notice may not be removed or altered from any source distribution.

Jean-loup Gailly        Mark Adler
jloup@gzip.org          madler@alumni.caltech.edu
```

## LLVM

The patches change LLVM's own files. The AEON back end was written for this project on LLVM's interfaces, and parts of it follow
back ends that come with LLVM, mainly Lanai and MSP430.

The licence is the Apache License 2.0 ([LICENSE](LICENSE)) with the [LLVM exceptions](LICENSES/LLVM-exception.txt). LLVM itself is not
in this repository; its own `LICENSE.TXT` comes with its source.

## Roboto

48 letters of the style Regular, drawn at 18 dots with four shades and stored in the text format BDF. The font file itself is not in this
repository. The letters stay under the font's licence; the pictures drawn with them do not have to.

```text
Copyright 2011 The Roboto Project Authors (https://github.com/googlefonts/roboto-classic)
```

The licence is the [SIL Open Font License 1.1](LICENSES/OFL-1.1.txt).
