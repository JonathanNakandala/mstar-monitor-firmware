//! Turning the command-line inputs into [`Function`]s: an image with address ranges, an ELF object, or a listing.

use std::fs;
use std::path::Path;

use crate::elf;
use crate::item::decode_bytes;
use crate::listing;
use crate::score::Function;

/// Parse `0x1234` or `1234` (hex) or a decimal number.
///
/// # Errors
/// Not a number.
pub fn number(text: &str) -> Result<u32, String> {
    let t = text.trim();
    let parsed = t.strip_prefix("0x").map_or_else(|| t.parse::<u32>().ok(), |h| u32::from_str_radix(h, 16).ok());
    parsed.ok_or_else(|| format!("`{text}` is not a number"))
}

/// One region of an image: start, end (exclusive), name.
pub type Span = (u32, u32, String);

/// Read a region table. Accepted headers: `start` and `end` (end is exclusive, as tables of function bodies write it), or
/// `address` and `size` (and optionally `name` and `status`; rows with status `not-code` or without a size (empty or `-`) are
/// skipped, the second number of the result counts the latter).
///
/// # Errors
/// Unreadable file, unknown header, bad number.
pub fn regions(path: &Path) -> Result<(Vec<Span>, usize), String> {
    let text = fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut lines = text.lines();
    let head: Vec<&str> = lines.next().unwrap_or("").split('\t').collect();
    let col = |n: &str| head.iter().position(|h| *h == n);
    let (mut out, mut skipped) = (Vec::new(), 0);
    for line in lines.filter(|l| !l.trim().is_empty()) {
        let cells: Vec<&str> = line.split('\t').collect();
        let cell = |n: &str| col(n).and_then(|i| cells.get(i)).copied();
        if cell("status") == Some("not-code") {
            continue;
        }
        if cell("size").is_some_and(|s| s.is_empty() || s == "-") {
            skipped += 1;
            continue;
        }
        let (start, end) = match (cell("start"), cell("end"), cell("address"), cell("size")) {
            (Some(s), Some(e), _, _) => (number(s)?, number(e)?),
            (_, _, Some(a), Some(n)) => (number(a)?, number(a)? + number(n)?),
            _ => return Err(format!("{}: header must hold start,end or address,size", path.display())),
        };
        let name = cell("name").map_or_else(|| format!("{start:#x}"), str::to_owned);
        out.push((start, end, name));
    }
    Ok((out, skipped))
}

/// Decode the given spans of an image whose first byte is at `base`; `shift` is added to every table address (a table
/// of labels that are not run addresses).
///
/// # Errors
/// A span outside the image.
pub fn image_functions(bytes: &[u8], base: u32, shift: u32, spans: &[Span]) -> Result<Vec<Function>, String> {
    let mut seen = std::collections::BTreeMap::<&str, usize>::new();
    for (_, _, name) in spans {
        *seen.entry(name.as_str()).or_default() += 1;
    }
    spans
        .iter()
        .map(|(start, end, name)| {
            let (start, end) = (&start.wrapping_add(shift), &end.wrapping_add(shift));
            let (a, b) = (start.checked_sub(base), end.checked_sub(base));
            let slice = a.zip(b).and_then(|(a, b)| bytes.get(a as usize..b as usize));
            let slice = slice.ok_or_else(|| format!("{name}: {start:#x}..{end:#x} is outside the image"))?;
            // A name two table rows share is keyed `name@0xADDR` (run address), as the evidence writers do.
            let shared = seen.get(name.as_str()).is_some_and(|n| *n > 1);
            let key = if name.starts_with("0x") || name.is_empty() {
                format!("{start:#x}")
            } else if shared {
                format!("{name}@{start:#x}")
            } else {
                name.clone()
            };
            Ok(Function { name: key, items: decode_bytes(*start, slice) })
        })
        .collect()
}

/// Decode every function-like region of an object, loaded at `base` (default 0).
///
/// # Errors
/// Not a readable ELF32 object.
pub fn object_functions(bytes: &[u8], base: u32) -> Result<Vec<Function>, String> {
    let obj = elf::read(bytes)?;
    let mut out = Vec::new();
    for r in &obj.regions {
        let slice = obj.text.get(r.start..r.end).unwrap_or(&[]);
        let mut items = decode_bytes(base + r.start as u32, slice);
        for it in &mut items {
            let off = (it.addr - base) as usize;
            it.symbolic = (off..off + usize::from(it.len)).any(|o| obj.relocated.contains(&o)) || it.symbolic;
        }
        if !items.is_empty() {
            out.push(Function { name: r.name.clone(), items });
        }
    }
    Ok(out)
}

/// Parse a listing as one function.
#[must_use]
pub fn listing_function(text: &str, base: u32, name: &str) -> Function {
    Function { name: name.to_owned(), items: listing::parse(base, text) }
}
