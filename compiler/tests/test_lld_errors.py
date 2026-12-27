"""ld.lld once stopped with a failed assertion on an unknown relocation type in a section without contents (.bss), because there was no place
to name. It is now a plain error that names the type. The object file is put together here byte by byte."""
import struct
import subprocess
from pathlib import Path

import pytest

import aeon_run as ar

pytestmark = pytest.mark.skipif(ar.LLD is None, reason="ld.lld is absent")
EM_AEON = 0x8466


def make_object(reloc_type: int, nobits: bool) -> bytes:
    names = [b"", b".bss" if nobits else b".data", b".rela.bss" if nobits else b".rela.data", b".symtab", b".strtab", b".shstrtab"]
    shstr = b"\0" + b"\0".join(n for n in names[1:]) + b"\0"
    off = {}
    p = 1
    for n in names[1:]:
        off[n] = p
        p += len(n) + 1
    strtab = b"\0sym\0"
    # symbols: null, one global defined in section 1 at 0 (st_name, st_value, st_size, st_info, st_other, st_shndx)
    symtab = struct.pack("<IIIBBH", 0, 0, 0, 0, 0, 0) + struct.pack("<IIIBBH", 1, 0, 4, (1 << 4) | 1, 0, 1)
    rela = struct.pack("<IIi", 0, (1 << 8) | reloc_type, 0)
    body = b""
    hdr = 52
    def add(b):
        nonlocal body
        o = hdr + len(body)
        body += b + b"\0" * (-len(b) % 4)
        return o
    o_data = add(b"" if nobits else b"\0\0\0\0")
    o_rela = add(rela)
    o_sym = add(symtab)
    o_str = add(strtab)
    o_shstr = add(shstr)
    shoff = hdr + len(body)

    def sh(name, typ, flags, offs, size, link, info, align, entsize):
        return struct.pack("<IIIIIIIIII", name, typ, flags, 0, offs, size, link, info, align, entsize)
    shs = sh(0, 0, 0, 0, 0, 0, 0, 0, 0)
    shs += sh(off[names[1]], 8 if nobits else 1, 3, o_data, 4, 0, 0, 4, 0)             # .bss / .data
    shs += sh(off[names[2]], 4, 0x40, o_rela, 12, 3, 1, 4, 12)                          # .rela.*: link .symtab (3), info section 1
    shs += sh(off[b".symtab"], 2, 0, o_sym, len(symtab), 4, 1, 4, 16)
    shs += sh(off[b".strtab"], 3, 0, o_str, len(strtab), 0, 0, 1, 0)
    shs += sh(off[b".shstrtab"], 3, 0, o_shstr, len(shstr), 0, 0, 1, 0)
    ident = b"\x7fELF" + bytes([1, 1, 1, 0]) + b"\0" * 8
    eh = ident + struct.pack("<HHIIIIIHHHHHH", 1, EM_AEON, 1, 0, 0, shoff, 2, 52, 0, 0, 40, 6, 5)
    return eh + body + shs


def link(tmp: Path, obj: bytes):
    (tmp / "o.o").write_bytes(obj)
    (tmp / "p.ld").write_text("ENTRY(sym)\nSECTIONS { . = 0x1000; .data : { *(.data*) } .bss : { *(.bss*) } }\n")
    return subprocess.run([str(ar.LLD), "-flavor", "gnu", "-m", "aeonelf", "-nostdlib", "-T", str(tmp / "p.ld"), "-o", str(tmp / "o.elf"), str(tmp / "o.o")],
                          capture_output=True, text=True)


def test_unsupported_relocation_in_a_bss_section_is_a_clean_error(tmp_path):
    r = link(tmp_path, make_object(69, nobits=True))
    assert r.returncode == 1, (r.returncode, r.stderr[-300:])      # an error, not a signal (abort is -6)
    assert "Assertion" not in r.stderr and "Stack dump" not in r.stderr
    assert "AEON relocation type R_AEON_69 is not supported" in r.stderr, r.stderr[-300:]


def test_unsupported_relocation_in_a_data_section_is_still_a_clean_error_with_a_place(tmp_path):
    r = link(tmp_path, make_object(69, nobits=False))
    assert r.returncode == 1 and "AEON relocation type R_AEON_69 is not supported" in r.stderr, r.stderr[-300:]
