"""A small reader of ELF32 object files for the tests: sections, symbols and RELA entries, in either byte order."""
from __future__ import annotations

import struct
from dataclasses import dataclass


@dataclass
class Section:
    name: str
    type: int
    flags: int
    offset: int
    size: int
    link: int
    info: int
    addralign: int
    entsize: int
    data: bytes


@dataclass
class Reloc:
    section: str       # the section the relocation applies to
    offset: int
    type: int
    sym: str
    addend: int


class Elf:
    def __init__(self, blob: bytes):
        self.blob = blob
        assert blob[:4] == b"\x7fELF" and blob[4] == 1, "ELF32 only"
        self.le = blob[5] == 1
        e = "<" if self.le else ">"
        self.e = e
        (self.type, self.machine, _, _, _, self.shoff, self.flags, _, _, _, shentsize, self.shnum,
         self.shstrndx) = struct.unpack(e + "HHIIIIIHHHHHH", blob[16:52])
        self.osabi, self.abiversion = blob[7], blob[8]
        raw = []
        for i in range(self.shnum):
            raw.append(struct.unpack(e + "IIIIIIIIII", blob[self.shoff + i * shentsize:self.shoff + (i + 1) * shentsize]))
        strtab = raw[self.shstrndx]
        self.sections: list[Section] = []
        for (name, typ, flags, _, off, size, link, info, align, ent) in raw:
            nm = self._str(blob, strtab[4] + name)
            data = b"" if typ == 8 else blob[off:off + size]
            self.sections.append(Section(nm, typ, flags, off, size, link, info, align, ent, data))

    @staticmethod
    def _str(blob: bytes, at: int) -> str:
        return blob[at:blob.index(b"\0", at)].decode("latin1")

    def section(self, name: str) -> Section | None:
        return next((s for s in self.sections if s.name == name), None)

    def symbols(self) -> list[tuple[str, int, int, int, int]]:
        """[(name, value, size, info, shndx)] of .symtab."""
        st = self.section(".symtab")
        if not st:
            return []
        names = self.sections[st.link].data
        out = []
        for i in range(0, len(st.data), 16):
            n, v, sz, info, other, shndx = struct.unpack(self.e + "IIIBBH", st.data[i:i + 16])
            out.append((names[n:names.index(b"\0", n)].decode("latin1"), v, sz, info, shndx))
        return out

    def relocs(self) -> list[Reloc]:
        syms = self.symbols()
        out = []
        for s in self.sections:
            if s.type != 4:
                continue
            target = self.sections[s.info].name
            for i in range(0, len(s.data), 12):
                off, info, add = struct.unpack(self.e + "IIi", s.data[i:i + 12])
                sym = syms[info >> 8]
                nm = sym[0] or self.sections[sym[4]].name if sym[4] < len(self.sections) else sym[0]
                out.append(Reloc(target, off, info & 0xFF, nm, add))
        return out
