//! The AEON ELF32 executable a linked program arrives as (`EM_AEON` 0x8466): the `PT_LOAD` segments and the entry.
//!
//! Only the program headers are read. Either byte order of the file's own header fields is accepted (`EI_DATA`); the
//! segment bytes are copied as they are, because the machine's memory order is the machine's, not the file's.

use crate::errors::usage;

/// `e_machine` of the AEON ELF output (llvm patch 0001, vendor objects).
pub const EM_AEON: u16 = 0x8466;
const PT_LOAD: u32 = 1;
const PT_NOTE: u32 = 4;

/// One loaded segment: `data` is `p_memsz` long (bytes past `p_filesz` are zero).
#[derive(Debug, PartialEq, Eq)]
pub struct Segment {
    /// `p_vaddr` (the link address; there is no separate load address on this board).
    pub addr: u32,
    /// The bytes to place.
    pub data: Vec<u8>,
}

/// The parsed program headers.
#[derive(Debug)]
pub struct Elf {
    /// `e_entry`.
    pub entry: u32,
    /// True for an `EI_DATA` little-endian header.
    pub little: bool,
    /// The `PT_LOAD` segments in file order.
    pub segments: Vec<Segment>,
    /// The contents of the `PT_NOTE` segments in file order.
    pub notes: Vec<Vec<u8>>,
}

/// True if the bytes start with the ELF magic.
pub fn is_elf(bytes: &[u8]) -> bool {
    bytes.starts_with(b"\x7fELF")
}

struct Reader<'a> {
    bytes: &'a [u8],
    little: bool,
}

impl Reader<'_> {
    fn u16(&self, at: usize) -> anyhow::Result<u16> {
        let b: [u8; 2] = self.get(at, 2)?.try_into().map_err(|_| usage("ELF: short read"))?;
        Ok(if self.little { u16::from_le_bytes(b) } else { u16::from_be_bytes(b) })
    }

    fn u32(&self, at: usize) -> anyhow::Result<u32> {
        let b: [u8; 4] = self.get(at, 4)?.try_into().map_err(|_| usage("ELF: short read"))?;
        Ok(if self.little { u32::from_le_bytes(b) } else { u32::from_be_bytes(b) })
    }

    fn get(&self, at: usize, len: usize) -> anyhow::Result<&[u8]> {
        at.checked_add(len)
            .and_then(|end| self.bytes.get(at..end))
            .ok_or_else(|| usage(format!("ELF: {len} bytes at offset {at:#x} lie outside the file")))
    }
}

/// Parses an ELF32 executable for `EM_AEON`.
pub fn parse(bytes: &[u8]) -> anyhow::Result<Elf> {
    let class = bytes.get(4).copied();
    let little = match bytes.get(5).copied() {
        Some(1) => true,
        Some(2) => false,
        other => return Err(usage(format!("ELF: unknown EI_DATA {other:?}"))),
    };
    if !is_elf(bytes) || class != Some(1) {
        return Err(usage("ELF: not an ELF32 file"));
    }
    let r = Reader { bytes, little };
    let (e_type, machine) = (r.u16(16)?, r.u16(18)?);
    if machine != EM_AEON {
        return Err(usage(format!("ELF: e_machine {machine:#06x} is not EM_AEON ({EM_AEON:#06x})")));
    }
    if e_type != 2 {
        return Err(usage(format!("ELF: e_type {e_type} is not ET_EXEC (2); link the object first")));
    }
    let (entry, phoff) = (r.u32(24)?, r.u32(28)? as usize);
    let (phentsize, phnum) = (usize::from(r.u16(42)?), usize::from(r.u16(44)?));
    if phnum != 0 && phentsize < 32 {
        return Err(usage(format!("ELF: program header size {phentsize} is below 32")));
    }
    let (mut segments, mut notes) = (Vec::new(), Vec::new());
    for i in 0..phnum {
        let at = phoff + i * phentsize;
        let p_type = r.u32(at)?;
        if p_type == PT_NOTE {
            // a note cannot stop a file from loading: one that lies outside the file is left out
            let place = (r.u32(at + 4)? as usize, r.u32(at + 16)? as usize);
            notes.extend(r.get(place.0, place.1).ok().map(<[u8]>::to_vec));
        }
        if p_type != PT_LOAD {
            continue;
        }
        let (offset, vaddr) = (r.u32(at + 4)? as usize, r.u32(at + 8)?);
        let (filesz, memsz) = (r.u32(at + 16)? as usize, r.u32(at + 20)? as usize);
        if filesz > memsz {
            return Err(usage(format!("ELF: segment {i}: p_filesz above p_memsz")));
        }
        if memsz > 0x1000_0000 {
            return Err(usage(format!("ELF: segment {i}: p_memsz {memsz:#x} is larger than the RAM")));
        }
        let mut data = r.get(offset, filesz)?.to_vec();
        data.resize(memsz, 0);
        segments.push(Segment { addr: vaddr, data });
    }
    if segments.iter().all(|s| s.data.is_empty()) {
        return Err(usage("ELF: no PT_LOAD segment with contents"));
    }
    Ok(Elf { entry, little, segments, notes })
}
