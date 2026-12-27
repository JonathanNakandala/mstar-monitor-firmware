//! Function symbols of a linked AEON ELF32 file, for `--abi-fn NAME`.

/// The value of the symbol `name` in the file's `.symtab`, if the file is an ELF32 with one.
pub fn lookup(bytes: &[u8], name: &str) -> Option<u32> {
    if !bytes.starts_with(b"\x7fELF") || bytes.get(4) != Some(&1) {
        return None;
    }
    let little = bytes.get(5) == Some(&1);
    let u16_at = |at: usize| {
        bytes
            .get(at..at + 2)
            .and_then(|b| b.try_into().ok())
            .map(|b: [u8; 2]| if little { u16::from_le_bytes(b) } else { u16::from_be_bytes(b) })
    };
    let u32_at = |at: usize| {
        bytes
            .get(at..at + 4)
            .and_then(|b| b.try_into().ok())
            .map(|b: [u8; 4]| if little { u32::from_le_bytes(b) } else { u32::from_be_bytes(b) })
    };
    let (shoff, shentsize, shnum) = (u32_at(32)? as usize, usize::from(u16_at(46)?), usize::from(u16_at(48)?));
    for i in 0..shnum {
        let sh = shoff + i * shentsize;
        if u32_at(sh + 4)? != 2 {
            continue; // not SHT_SYMTAB
        }
        let (off, size, link, entsize) = (
            u32_at(sh + 16)? as usize,
            u32_at(sh + 20)? as usize,
            u32_at(sh + 24)? as usize,
            u32_at(sh + 36)? as usize,
        );
        let strsh = shoff + link * shentsize;
        let (stroff, strsize) = (u32_at(strsh + 16)? as usize, u32_at(strsh + 20)? as usize);
        let strtab = bytes.get(stroff..stroff.checked_add(strsize)?)?;
        for k in 0..size / entsize.max(16) {
            let at = off + k * entsize.max(16);
            let n = u32_at(at)? as usize;
            let tail = strtab.get(n..)?;
            let end = tail.iter().position(|b| *b == 0)?;
            if tail.get(..end)? == name.as_bytes() {
                return u32_at(at + 4);
            }
        }
    }
    None
}
