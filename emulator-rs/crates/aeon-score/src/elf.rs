//! A minimal ELF32 relocatable-object reader: the `.text` bytes, the symbols that start code in it, and the offsets that
//! carry a relocation. Enough for `aeon-mc asm` objects; anything else is an error, not a guess.

use std::collections::BTreeSet;

/// One function-like region of `.text`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Region {
    /// Symbol name, or `.text` for the whole section.
    pub name: String,
    /// Offset inside `.text`.
    pub start: usize,
    /// Offset one past the end.
    pub end: usize,
}

/// What the scorer needs from an object.
#[derive(Debug)]
pub struct Object {
    /// The `.text` bytes (instruction bytes MSB first).
    pub text: Vec<u8>,
    /// Regions, in address order.
    pub regions: Vec<Region>,
    /// `.text` offsets that carry a relocation.
    pub relocated: BTreeSet<usize>,
}

struct Reader<'a> {
    data: &'a [u8],
    little: bool,
}

impl Reader<'_> {
    fn u16(&self, at: usize) -> Option<usize> {
        let b: [u8; 2] = self.data.get(at..at + 2)?.try_into().ok()?;
        Some(usize::from(if self.little { u16::from_le_bytes(b) } else { u16::from_be_bytes(b) }))
    }

    fn u32(&self, at: usize) -> Option<usize> {
        let b: [u8; 4] = self.data.get(at..at + 4)?.try_into().ok()?;
        usize::try_from(if self.little { u32::from_le_bytes(b) } else { u32::from_be_bytes(b) }).ok()
    }

    fn cstr(&self, at: usize) -> String {
        let tail = self.data.get(at..).unwrap_or(&[]);
        String::from_utf8_lossy(tail.split(|b| *b == 0).next().unwrap_or(&[])).into_owned()
    }
}

struct Section {
    name: String,
    kind: usize,
    offset: usize,
    size: usize,
    link: usize,
    info: usize,
}

fn sections(r: &Reader) -> Option<Vec<Section>> {
    let shoff = r.u32(32)?;
    let (entsize, count, names) = (r.u16(46)?, r.u16(48)?, r.u16(50)?);
    let raw = |i: usize, field: usize| r.u32(shoff + i * entsize + field);
    let strtab = raw(names, 16)?;
    (0..count)
        .map(|i| {
            Some(Section {
                name: r.cstr(strtab + raw(i, 0)?),
                kind: raw(i, 4)?,
                offset: raw(i, 16)?,
                size: raw(i, 20)?,
                link: raw(i, 24)?,
                info: raw(i, 28)?,
            })
        })
        .collect()
}

fn code_symbols(r: &Reader, secs: &[Section], text_index: usize) -> Option<Vec<(String, usize)>> {
    let Some(symtab) = secs.iter().find(|s| s.name == ".symtab") else { return Some(Vec::new()) };
    let names = secs.get(symtab.link)?.offset;
    let mut out = Vec::new();
    for i in 0..symtab.size / 16 {
        let at = symtab.offset + i * 16;
        let (name, value) = (r.u32(at)?, r.u32(at + 4)?);
        let (info, shndx) = (*r.data.get(at + 12)?, r.u16(at + 14)?);
        let label = r.cstr(names + name);
        if shndx == text_index && info & 0xf != 3 && !label.is_empty() && !label.starts_with(".L") {
            out.push((label, value));
        }
    }
    Some(out)
}

fn relocated(r: &Reader, secs: &[Section], text_index: usize) -> Option<BTreeSet<usize>> {
    let mut out = BTreeSet::new();
    for s in secs.iter().filter(|s| s.kind == 4 && s.info == text_index) {
        for i in 0..s.size / 12 {
            out.insert(r.u32(s.offset + i * 12)?);
        }
    }
    Some(out)
}

fn regions(mut syms: Vec<(String, usize)>, len: usize) -> Vec<Region> {
    syms.sort_by_key(|(_, v)| *v);
    syms.dedup_by_key(|(_, v)| *v);
    if syms.is_empty() || syms.first().is_some_and(|(_, v)| *v > 0) {
        syms.insert(0, (".text".to_owned(), 0));
    }
    let ends: Vec<usize> = syms.iter().skip(1).map(|(_, v)| *v).chain([len]).collect();
    syms.into_iter().zip(ends).map(|((name, start), end)| Region { name, start, end }).collect()
}

/// Read an object.
///
/// # Errors
/// Not an ELF32 file, truncated, or without a `.text` section.
pub fn read(data: &[u8]) -> Result<Object, String> {
    if data.get(..5) != Some(b"\x7fELF\x01") {
        return Err("not an ELF32 file".to_owned());
    }
    let r = Reader { data, little: data.get(5) == Some(&1) };
    let secs = sections(&r).ok_or("truncated section table")?;
    let text_index = secs.iter().position(|s| s.name == ".text").ok_or("no .text section")?;
    let text_sec = secs.get(text_index).ok_or("no .text section")?;
    let text = data.get(text_sec.offset..text_sec.offset + text_sec.size).ok_or("truncated .text")?.to_vec();
    let syms = code_symbols(&r, &secs, text_index).ok_or("truncated symbol table")?;
    let relocated = relocated(&r, &secs, text_index).ok_or("truncated relocation table")?;
    Ok(Object { regions: regions(syms, text.len()), text, relocated })
}
