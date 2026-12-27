//! `emu decode <hex bytes | file>`: disassemble with the vendor syntax.

use crate::cli::{DecodeArgs, NameSet};
use crate::errors::usage;
use crate::load::read_file;
use crate::record::hex;
use emu_aeon_decode::{decode, vendor_text};
use emu_core::Addr;
use std::path::Path;

fn parse_hex(text: &str) -> anyhow::Result<Vec<u8>> {
    let digits: String = text.chars().filter(|c| !c.is_whitespace() && *c != ',').collect();
    let digits = digits.strip_prefix("0x").unwrap_or(&digits);
    if !digits.len().is_multiple_of(2) || !digits.chars().all(|c| c.is_ascii_hexdigit()) {
        return Err(usage(format!("{text:?} is neither an existing file nor an even number of hex digits")));
    }
    (0..digits.len())
        .step_by(2)
        .map(|i| {
            digits.get(i..i + 2).and_then(|p| u8::from_str_radix(p, 16).ok()).ok_or_else(|| usage("bad hex digits"))
        })
        .collect()
}

/// Runs the command.
pub fn run(a: &DecodeArgs) -> anyhow::Result<u8> {
    let (bytes, file_position) = if Path::new(&a.input).is_file() {
        let all = read_file(Path::new(&a.input))?;
        (all.get(a.offset as usize..).map(<[u8]>::to_vec).unwrap_or_default(), a.offset)
    } else {
        (parse_hex(&a.input)?, 0)
    };
    // `--pc` names the address of the first decoded byte; the file offset only picks the bytes.
    let base = a.pc.unwrap_or(file_position);
    let mut at = 0usize;
    for _ in 0..a.count {
        let Some(rest) = bytes.get(at..).filter(|r| !r.is_empty()) else { break };
        let pc = base.wrapping_add(u32::try_from(at).unwrap_or(u32::MAX));
        match decode(Addr::new(pc), rest) {
            Ok((insn, len)) => {
                let raw: String = hex(rest.get(..len).unwrap_or(rest));
                let text = match a.names {
                    NameSet::Repo => insn.to_string(),
                    NameSet::Vendor => vendor_text(&insn.to_string()),
                };
                println!("{pc:#010x}  {raw:<8}  {text}");
                at += len.max(1);
            }
            Err(e) => {
                println!("{pc:#010x}  (truncated: {e})");
                break;
            }
        }
    }
    Ok(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hex_forms() {
        assert_eq!(parse_hex("85 29").ok(), Some(vec![0x85, 0x29]));
        assert_eq!(parse_hex("0x8529").ok(), Some(vec![0x85, 0x29]));
        assert!(parse_hex("852").is_err());
        assert!(parse_hex("zz").is_err());
    }
}
